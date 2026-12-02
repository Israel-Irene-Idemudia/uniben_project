import hashlib
import secrets
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError, PermissionDenied
from accounts.social import blocked, peers
from cbt.past_questions_services import require_active
from common.flags import is_enabled
from common.services import log_audit
from news.services import university_id_for
from .models import Classroom, ClassroomMember, Assignment, Submission, RoomPractice, RoomPracticeAttempt


def require_rooms(user):
    require_active(user)
    if not is_enabled("classrooms", user) or university_id_for(user) is None:
        raise NotFound("Classrooms unavailable.")


def room_for(user, pk, *, owner=False, write=False, lock=False):
    require_rooms(user)
    query = Classroom.objects.filter(pk=pk, university_id=university_id_for(user))
    if lock:
        query = query.select_for_update()
    room = query.first()
    from news.models import HiddenContent
    from accounts.account_state import ACTIVE, get_account_state
    if (room is None or HiddenContent.objects.filter(kind="room", object_id=pk).exists()
            or blocked(user, room.owner) or not room.owner.is_active or get_account_state(room.owner) != ACTIVE):
        raise NotFound("Room not found.")
    if not ClassroomMember.objects.filter(room=room, user=user, state="active").exists():
        raise NotFound("Room not found.")
    if owner and room.owner_id != user.pk:
        raise PermissionDenied("Only the room owner can perform this action.")
    if write and room.state != "open":
        raise ValidationError("The room is closed.")
    return room


def audit(user, room, action, after=None):
    log_audit(actor=user, action="classroom."+action, target_type="Classroom", target_id=room.pk,
              after=after, reason="Explicit authorized classroom action")


def code_pair():
    code = secrets.token_urlsafe(24)
    return code, hashlib.sha256(code.encode()).hexdigest()


@transaction.atomic
def create_room(user, data):
    require_rooms(user)
    code, digest = code_pair()
    room = Classroom.objects.create(owner=user, university_id=university_id_for(user), code_hash=digest, **data)
    ClassroomMember.objects.create(room=room, user=user, joined_at=timezone.now())
    audit(user, room, "create")
    return room, code if room.privacy == "code" else None


@transaction.atomic
def join(user, pk, code=""):
    require_rooms(user)
    room = Classroom.objects.select_for_update().filter(pk=pk, university_id=university_id_for(user), state="open").first()
    from news.models import HiddenContent
    from accounts.account_state import ACTIVE, get_account_state
    if (room is None or HiddenContent.objects.filter(kind="room", object_id=pk).exists()
            or blocked(user, room.owner) or not room.owner.is_active or get_account_state(room.owner) != ACTIVE):
        raise NotFound("Room not found.")
    member = ClassroomMember.objects.filter(room=room, user=user).first()
    if member and member.state == "banned":
        raise NotFound("Room not found.")
    if member and member.state == "active":
        return member
    invited = member and member.state == "invited"
    valid_code = room.privacy == "code" and bool(code) and secrets.compare_digest(room.code_hash, hashlib.sha256(code.encode()).hexdigest())
    if not invited and not valid_code:
        raise NotFound("Room not found.")
    if member is None:
        member = ClassroomMember(room=room, user=user)
    member.state, member.joined_at, member.share_progress = "active", timezone.now(), False
    member.save()
    audit(user, room, "join")
    return member


@transaction.atomic
def manage(user, pk, action, target_id=None):
    room = room_for(user, pk, owner=True, write=True, lock=True)
    code = None
    if action == "rotate":
        code, room.code_hash = code_pair()
        room.save(update_fields=["code_hash"])
    elif action == "close":
        room.state = "closed"
        room.save(update_fields=["state"])
    elif action in {"invite", "remove", "ban"}:
        target = peers(user).filter(pk=target_id).first()
        if target is None or target.pk == user.pk or blocked(user, target):
            raise NotFound("Student not found.")
        require_active(target)
        member = ClassroomMember.objects.filter(room=room, user=target).first()
        if action == "invite" and member and member.state in {"active", "banned"}:
            raise ValidationError("Member cannot be invited in the current state.")
        if member is None:
            if action != "invite":
                raise NotFound("Member not found.")
            member = ClassroomMember(room=room, user=target)
        member.state = {"invite": "invited", "remove": "removed", "ban": "banned"}[action]
        member.share_progress = False
        member.save()
    else:
        raise ValidationError("Unsupported room action.")
    audit(user, room, action, {"target_id": target_id} if target_id else None)
    return {"status": "ok", **({"join_code": code} if code and room.privacy == "code" else {})}


@transaction.atomic
def submit(user, pk, assignment_id, text):
    room = room_for(user, pk, write=True, lock=True)
    assignment = Assignment.objects.filter(room=room, pk=assignment_id).first()
    if assignment is None:
        raise NotFound("Assignment not found.")
    if assignment.due_at and timezone.now() >= assignment.due_at:
        raise ValidationError("The assignment deadline has passed.")
    old = Submission.objects.filter(assignment=assignment, user=user).first()
    if old and old.state != "revision":
        raise ValidationError("Already submitted; only requested revisions may be resubmitted.")
    row, _ = Submission.objects.update_or_create(assignment=assignment, user=user,
        defaults={"text": text, "state": "submitted", "reviewer": None, "reviewed_at": None})
    audit(user, room, "submit", {"submission": row.pk})
    return row


@transaction.atomic
def start_practice(user, pk, practice_id):
    room = room_for(user, pk, write=True, lock=True)
    practice = RoomPractice.objects.filter(room=room, pk=practice_id).first()
    if practice is None:
        raise NotFound("Practice not found.")
    old = RoomPracticeAttempt.objects.filter(practice=practice, user=user).first()
    if old:
        return old.session
    from cbt.past_questions_services import start_session
    session = start_session(student=user, config=practice.config)
    RoomPracticeAttempt.objects.create(practice=practice, user=user, session=session)
    audit(user, room, "practice.start", {"session": str(session.pk)})
    return session
