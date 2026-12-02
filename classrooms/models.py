from django.conf import settings
from django.db import models


class Classroom(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    name = models.CharField(max_length=120)
    objective = models.CharField(max_length=1000)
    privacy = models.CharField(max_length=16, choices=[("code", "Code only"), ("invite", "Invite only")])
    code_hash = models.CharField(max_length=64)
    state = models.CharField(max_length=16, default="open", choices=[("open", "Open"), ("closed", "Closed")])
    created_at = models.DateTimeField(auto_now_add=True)


class ClassroomMember(models.Model):
    room = models.ForeignKey(Classroom, on_delete=models.PROTECT, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    state = models.CharField(max_length=16, default="active", choices=[(s, s) for s in ("invited", "active", "removed", "banned")])
    share_progress = models.BooleanField(default=False)
    joined_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["room", "user"], name="uniq_room_member")]


class Assignment(models.Model):
    room = models.ForeignKey(Classroom, on_delete=models.PROTECT, related_name="assignments")
    title = models.CharField(max_length=160)
    instructions = models.TextField()
    due_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Submission(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    text = models.TextField()
    state = models.CharField(max_length=16, default="submitted", choices=[("submitted", "Submitted"), ("complete", "Complete"), ("revision", "Revision requested")])
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviewed_classwork", null=True)
    reviewed_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["assignment", "user"], name="uniq_assignment_submission")]


class RoomPractice(models.Model):
    room = models.ForeignKey(Classroom, on_delete=models.PROTECT, related_name="practices")
    title = models.CharField(max_length=160)
    config = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class RoomPracticeAttempt(models.Model):
    practice = models.ForeignKey(RoomPractice, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    session = models.OneToOneField("cbt.PastQuestionsSession", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["practice", "user"], name="uniq_room_practice_student")]


class RoomCourseShare(models.Model):
    room = models.ForeignKey(Classroom, on_delete=models.PROTECT, related_name="course_shares")
    section = models.ForeignKey("course.CourseSection", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["room", "section"], name="uniq_room_section_share")]
