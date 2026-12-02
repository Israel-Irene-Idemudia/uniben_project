from accounts.social import blocked
from accounts.account_state import ACTIVE, get_account_state
from common.flags import is_enabled
from common.jobs import enqueue
from notifications.inbox import create_notification


def notify_members(room, actor, event, title):
    for member in room.members.filter(state="active").exclude(user=actor).select_related("user"):
        if not member.user.is_active or get_account_state(member.user) != ACTIVE or blocked(actor, member.user) or not is_enabled("classrooms", member.user):
            continue
        row = create_notification(user=member.user, category="classroom", title=title, message=room.name,
                                  key=f"room:{room.pk}:{event}:{member.user_id}", deep_link=f"/classrooms/{room.pk}")
        enqueue("push", f"push:{row.pk}", {"notification_id": row.pk})
