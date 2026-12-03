"""WeChat template-message dispatch, replaced by a persisted stub."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PushMessage, StubWechatMessage, Subscriber
from .serializers import push_dict

TEMPLATE_ID = "tmpl-podcast-new-episode"


def dispatch_publish_pushes(session: Session, episode, program, feed_base_url: str) -> list[dict]:
    subscribers = session.scalars(
        select(Subscriber).where(Subscriber.program_id == program.id, Subscriber.status == "active")
    ).all()
    sent: list[dict] = []
    for subscriber in subscribers:
        payload = {
            "episode_id": str(episode.id),
            "title": episode.title,
            "program": program.title,
            "url": f"{feed_base_url}/podcasts/{program.slug}/episodes/{episode.id}",
            "thing1": "新一期已上线",
        }
        stub_row = StubWechatMessage(
            openid=subscriber.external_id,
            template_id=TEMPLATE_ID,
            payload=payload,
            status="accepted",
        )
        session.add(stub_row)
        session.flush()
        message = PushMessage(
            subscriber_id=subscriber.id,
            episode_id=episode.id,
            channel="wechat",
            status="sent",
            provider_message_id=f"wxstub-{stub_row.id.hex[:12]}",
            payload=payload,
        )
        session.add(message)
        session.flush()
        sent.append(push_dict(message))
    return sent
