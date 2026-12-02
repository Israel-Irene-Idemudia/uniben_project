from django.db import models
from django.conf import settings


class University(models.Model):
    """A university served by Skholar (multi-university foundation).

    UNIBEN is the first and, for now, only row (seeded by migration). The
    university is reached through Faculty: Department and Level already hang
    off Faculty, so existing student records need no new columns. Retire a
    university with is_active, never delete it (PROTECT on Faculty).
    """

    name = models.CharField(max_length=200)
    # Short stable identifier, e.g. "UNIBEN". Unique: there are no existing
    # rows to clean, unlike Faculty.code and Department.code.
    code = models.SlugField(max_length=20, unique=True)
    short_name = models.CharField(max_length=50, blank=True)
    competition_timezone = models.CharField(max_length=64, blank=True, help_text="Approved IANA timezone for future university competition periods")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]
        verbose_name_plural = "universities"

    def clean(self):
        super().clean()
        if self.competition_timezone:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            from django.core.exceptions import ValidationError
            try:
                ZoneInfo(self.competition_timezone)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValidationError({"competition_timezone": "Use an approved IANA timezone."}) from None
        stored_zone = type(self).objects.filter(pk=self.pk).values_list("competition_timezone", flat=True).first() if self.pk else None
        if self.pk and stored_zone != self.competition_timezone:
            from xp.models import PracticeRewardPolicy, StudentRewardPolicy
            if PracticeRewardPolicy.objects.filter(university_id=self.pk).exclude(day_timezone=self.competition_timezone).exists() or StudentRewardPolicy.objects.filter(university_id=self.pk).exclude(day_timezone=self.competition_timezone).exists():
                from django.core.exceptions import ValidationError
                raise ValidationError({"competition_timezone": "Existing reward calendars require a separately reviewed timezone migration."})
            from rewards.models import CoinTransaction
            if CoinTransaction.objects.filter(university_id=self.pk, kind="award").exists():
                from django.core.exceptions import ValidationError
                raise ValidationError({"competition_timezone": "Existing Coin reward calendars require a separately reviewed timezone migration."})

    def __str__(self):
        return self.short_name or self.name


class Faculty(models.Model):
    name = models.CharField(max_length=200)
    # Phase 2.2 (BE-02.1). Nullable and NOT unique on purpose: production data
    # has not been checked for duplicates yet (task 2.1). Retire with
    # is_active instead of deleting, because deleting cascades to results.
    code = models.CharField(max_length=20, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    # Nullable so the migration is additive; the data migration points every
    # existing faculty at UNIBEN. PROTECT: retiring a university must never
    # cascade into faculties, departments and student results.
    university = models.ForeignKey(
        "core.University",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="faculties",
    )

    def __str__(self):
        return self.name


class Department(models.Model):
    name = models.CharField(max_length=200)
    faculty = models.ForeignKey('core.Faculty', on_delete=models.CASCADE, related_name='departments')
    code = models.CharField(max_length=20, blank=True, null=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.faculty.name} - {self.name}"


class CourseArea(models.Model):  # optional (for departments that have areas)
    name = models.CharField(max_length=200)
    department = models.ForeignKey('core.Department', on_delete=models.CASCADE, related_name='course_areas')

    def __str__(self):
        return f"{self.department.name} - {self.name}"


class Level(models.Model):
    name = models.CharField(max_length=20)  # e.g. "100L", "200L"
    department = models.ForeignKey('core.Department', on_delete=models.CASCADE, related_name='levels')
    course_area = models.ForeignKey('core.CourseArea', on_delete=models.CASCADE, null=True, blank=True, related_name='levels')

    def __str__(self):
        return f"{self.department.name} - {self.name}"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['department', 'course_area', 'name'],
                name='uniq_level_per_dept_area_name',
            )
        ]


class Course(models.Model):
    code = models.CharField(max_length=20)   # e.g. "MTH101"
    title = models.CharField(max_length=200)
    # ADDED: semester field as an integer.
    semester = models.IntegerField(default=1) # Using 1 for 1st semester, 2 for 2nd
    level = models.ForeignKey('core.Level', on_delete=models.CASCADE, related_name='courses')

    def __str__(self):
        return f"{self.code} - {self.title} ({self.semester} Semester)"

    class Meta:
        constraints = [
             # UPDATED: The constraint now includes 'semester' to ensure a course
             # code is unique within a specific level and semester.
            models.UniqueConstraint(
                fields=['level', 'code', 'semester'],
                name='uniq_course_per_level_semester',
            )
        ]

class ContactMessage(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    subject = models.CharField(max_length=255)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.subject


class CampusLocation(models.Model):
    """
    Represents a point of interest on the campus map.
    Managed via admin panel - no app updates needed for new locations.
    """
    CATEGORY_CHOICES = [
        ('faculty', 'Faculty'),
        ('hostel', 'Hostel'),
        ('admin', 'Admin'),
        ('landmark', 'Landmark'),
        ('sports', 'Sports'),
        ('health', 'Health'),
        ('religious', 'Religious'),
        ('commercial', 'Commercial'),
    ]
    
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='landmark')
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    description = models.TextField(blank=True, help_text="Optional description or directions")
    is_active = models.BooleanField(default=True, help_text="Inactive locations won't show on the map")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'name']

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"


class GlobalPrompt(models.Model):
    """
    Singleton model to control the global 'Windows Prompt' or countdown alert.
    """
    PROMPT_TYPES = [
        ('STANDARD', 'Standard Announcement'),
        ('UPDATE', 'Actionable Update'),
        ('COUNTDOWN', 'Live Countdown'),
        ('CRITICAL', 'Critical/Non-dismissible Alert'),
    ]

    is_active = models.BooleanField(default=False)
    prompt_type = models.CharField(max_length=20, choices=PROMPT_TYPES, default='STANDARD')
    title = models.CharField(max_length=255)
    message = models.TextField()
    button_text = models.CharField(max_length=50, blank=True)
    action_route = models.CharField(max_length=255, blank=True)
    target_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Global Prompt'
        verbose_name_plural = 'Global Prompts'

    def save(self, *args, **kwargs):
        # If this prompt is being saved as active, deactivate all other prompts
        if self.is_active:
            GlobalPrompt.objects.exclude(pk=self.pk).update(is_active=False)
        super(GlobalPrompt, self).save(*args, **kwargs)

    def __str__(self):
        return f"Global Prompt: {self.title} ({self.prompt_type})"
