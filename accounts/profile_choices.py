"""Choice lists for the academic profile (#55). Owner: E, in B's accounts app.

Kept apart from models.py so forms, views, the admin and (later) the resume
importer can share them without importing each other.
"""

from django.db import models

# Two-letter codes match Institution.state and the /colleges/ state filter.
US_STATES = [
    ("AL", "Alabama"), ("AK", "Alaska"), ("AZ", "Arizona"), ("AR", "Arkansas"), ("CA", "California"),
    ("CO", "Colorado"), ("CT", "Connecticut"), ("DE", "Delaware"), ("DC", "District of Columbia"),
    ("FL", "Florida"), ("GA", "Georgia"), ("HI", "Hawaii"), ("ID", "Idaho"), ("IL", "Illinois"),
    ("IN", "Indiana"), ("IA", "Iowa"), ("KS", "Kansas"), ("KY", "Kentucky"), ("LA", "Louisiana"),
    ("ME", "Maine"), ("MD", "Maryland"), ("MA", "Massachusetts"), ("MI", "Michigan"), ("MN", "Minnesota"),
    ("MS", "Mississippi"), ("MO", "Missouri"), ("MT", "Montana"), ("NE", "Nebraska"), ("NV", "Nevada"),
    ("NH", "New Hampshire"), ("NJ", "New Jersey"), ("NM", "New Mexico"), ("NY", "New York"),
    ("NC", "North Carolina"), ("ND", "North Dakota"), ("OH", "Ohio"), ("OK", "Oklahoma"), ("OR", "Oregon"),
    ("PA", "Pennsylvania"), ("RI", "Rhode Island"), ("SC", "South Carolina"), ("SD", "South Dakota"),
    ("TN", "Tennessee"), ("TX", "Texas"), ("UT", "Utah"), ("VT", "Vermont"), ("VA", "Virginia"),
    ("WA", "Washington"), ("WV", "West Virginia"), ("WI", "Wisconsin"), ("WY", "Wyoming"),
    ("PR", "Puerto Rico"), ("GU", "Guam"), ("VI", "U.S. Virgin Islands"),
]


class Citizenship(models.TextChoices):
    US_CITIZEN = "us_citizen", "U.S. citizen"
    PERMANENT_RESIDENT = "permanent_resident", "U.S. permanent resident"
    INTERNATIONAL = "international", "International student"
    PREFER_NOT = "prefer_not", "Prefer not to say"


class YesNoUnsure(models.TextChoices):
    YES = "yes", "Yes"
    NO = "no", "No"
    UNSURE = "unsure", "Not sure"


class SchoolType(models.TextChoices):
    PUBLIC = "public", "Public"
    PRIVATE = "private", "Private"
    CHARTER = "charter", "Charter"
    HOMESCHOOL = "homeschool", "Homeschool"
    INTERNATIONAL = "international", "International school"
    OTHER = "other", "Other"


# Values are strings because a choice must round-trip through HTML; the model
# stores the scale as a decimal and validates GPAs against it.
GPA_SCALES = [("4.0", "4.0"), ("4.3", "4.3"), ("5.0", "5.0"), ("100", "100")]
DEFAULT_GPA_SCALE = "4.0"


class EnglishTest(models.TextChoices):
    TOEFL = "toefl", "TOEFL iBT"
    IELTS = "ielts", "IELTS Academic"
    DUOLINGO = "duolingo", "Duolingo English Test"


# (lowest, highest) score each test reports.
ENGLISH_TEST_RANGES = {
    EnglishTest.TOEFL: (0, 120),
    EnglishTest.IELTS: (0, 9),
    EnglishTest.DUOLINGO: (10, 160),
}


class ActivityCategory(models.TextChoices):
    """A shortened version of the Common App's activity types."""

    ACADEMIC = "academic", "Academic or science club"
    ARTS = "arts", "Art, music or theater"
    ATHLETICS = "athletics", "Athletics"
    SERVICE = "service", "Community service"
    LEADERSHIP = "leadership", "Student government or leadership"
    RESEARCH = "research", "Research"
    WORK = "work", "Work or internship"
    COMPUTING = "computing", "Computing or robotics"
    DEBATE = "debate", "Debate, speech or Model UN"
    MEDIA = "media", "Journalism or publication"
    FAMILY = "family", "Family responsibilities"
    OTHER = "other", "Other"


class HonorLevel(models.TextChoices):
    SCHOOL = "school", "School"
    REGIONAL = "regional", "Regional"
    STATE = "state", "State"
    NATIONAL = "national", "National"
    INTERNATIONAL = "international", "International"


class GradeLevel(models.TextChoices):
    NINTH = "9", "9th grade"
    TENTH = "10", "10th grade"
    ELEVENTH = "11", "11th grade"
    TWELFTH = "12", "12th grade"
    POST = "post", "After high school"


# Common App limits; also keep the edit page a sensible length.
MAX_ACTIVITIES = 10
MAX_HONORS = 5
MAX_MAJORS = 3
MAJOR_MAX_LENGTH = 60  # the /colleges/ major filter truncates keywords to 60 characters
