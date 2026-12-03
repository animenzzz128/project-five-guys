"""Pages of the AI chat.  Owner: C.

/chat/        ask questions about colleges; answers use only our data and cite it (see ai/rag.py)
/chat/notes/  the notes the chat cites as [D1], [D2]..., so every citation opens a readable page
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from . import hybrid, rag
from .chat_forms import ChatPreferenceForm
from .chat_models import ChatMessage, ChatPreference, ChatSession

EXAMPLES = (
    "UCLA 和 UC San Diego 哪个一年总花费更低？",
    "What is Bowdoin College's graduation rate?",
    "Public universities in Texas where graduates earn well",
    "What does retention rate mean?",
    "Which college on my shortlist has the lowest total cost?",
    "Compare my SAT with the schools on my shortlist.",
    "Which schools on my shortlist exceed my saved budget?",
)


def _latest_session(user):
    return ChatSession.objects.filter(user=user).first() or ChatSession.objects.create(user=user)


@login_required
def chat(request):
    pref = ChatPreference.objects.filter(user=request.user).first()
    form = ChatPreferenceForm(instance=pref)
    if request.method == "POST" and "save_preferences" in request.POST:
        form = ChatPreferenceForm(request.POST, instance=pref)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.user = request.user
            saved.save()
            messages.success(request, "Ask AI preferences saved.")
            return redirect(reverse("ai_chat") + "#preferences")
        return _page(request, form)
    if request.method == "POST":
        if "new" in request.POST:
            ChatSession.objects.create(user=request.user)
            return redirect("ai_chat")
        raw = request.POST.get("example") or request.POST.get("text") or ""
        question = " ".join(raw.replace(chr(0), "").split())
        if not question:
            messages.error(request, "Type a question first.")
            return redirect("ai_chat")
        if len(question) > rag.MAX_QUESTION:
            messages.error(request, f"Keep your question to {rag.MAX_QUESTION} characters or fewer.")
            return redirect("ai_chat")
        session = _latest_session(request.user)
        history = list(session.messages.all())
        # Saved first, so the question survives even if the worker is stopped while the model is still answering.
        ChatMessage.objects.create(session=session, role=ChatMessage.Role.USER, text=question)
        reply = rag.ask(question, history, request.user, state=session.state)
        if reply.route and reply.route.get("type") != "out_of_scope":
            session.state = hybrid.route_state(reply.route)
            session.save(update_fields=["state"])
        ChatMessage.objects.create(session=session, role=ChatMessage.Role.ASSISTANT, text=reply.text,
                                   sources=reply.sources, notice=reply.notice)
        return redirect(f"{reverse('ai_chat')}#latest")

    return _page(request, form)


def _page(request, form):
    session = ChatSession.objects.filter(user=request.user).first()
    return render(request, "ai/chat.html", {
        "preference_form": form,
        "history": list(session.messages.all()) if session else [],
        "examples": EXAMPLES,
        "prefill": " ".join(request.GET.get("q", "").split())[:rag.MAX_QUESTION],
        "max_question": rag.MAX_QUESTION,
    })


def notes(request):
    return render(request, "ai/notes.html", {"notes": rag.notes()})
