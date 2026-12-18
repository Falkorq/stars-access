from dataclasses import dataclass
from types import SimpleNamespace

from bot.access import Access, inspect_channel


@dataclass(frozen=True)
class Sub:
    user_id: int
    chat_id: int
    expires_at: int


@dataclass(frozen=True)
class Ch:
    chat_id: int
    title: str
    enabled: bool = True


class Store:
    def __init__(self):
        self.channels = {-100123: Ch(-100123, "Private")}
        self.subs = {}
        self.removed = []
        self.reminded = []

    def channel(self, chat_id):
        return self.channels.get(int(chat_id))

    def subscription(self, user_id, chat_id):
        return self.subs.get((int(user_id), int(chat_id)))

    def expired(self, now):
        return [s for s in self.subs.values() if s.expires_at <= now]

    def due_reminders(self, now):
        return [s for s in self.subs.values() if now < s.expires_at <= now + 86400 and s not in self.reminded]

    def mark_removed(self, sub):
        self.removed.append(sub)
        self.subs.pop((sub.user_id, sub.chat_id), None)

    def mark_reminded(self, sub):
        self.reminded.append(sub)


class Bot:
    def __init__(self):
        self.created = []
        self.approved = []
        self.declined = []
        self.sent = []
        self.members = {}

    async def create_chat_invite_link(self, **kwargs):
        self.created.append(kwargs)
        return SimpleNamespace(invite_link="https://t.me/+short", name=kwargs["name"])

    async def approve_chat_join_request(self, chat_id, user_id): self.approved.append((chat_id, user_id))
    async def decline_chat_join_request(self, chat_id, user_id): self.declined.append((chat_id, user_id))
    async def send_message(self, chat_id, text, **kwargs): self.sent.append((chat_id, text, kwargs))
    async def get_chat_member(self, chat_id, user_id): return self.members.get((chat_id, user_id), SimpleNamespace(status="left"))
    async def ban_chat_member(self, *args, **kwargs): pass
    async def unban_chat_member(self, *args, **kwargs): pass


class InspectBot:
    async def get_chat(self, chat_id): return SimpleNamespace(type="channel", username=None, title="Private")
    async def get_me(self): return SimpleNamespace(id=99)
    async def get_chat_member(self, chat_id, user_id): return SimpleNamespace(status="administrator", can_invite_users=True, can_restrict_members=True)


def run(coro):
    import asyncio
    return asyncio.run(coro)


def test_inspect_channel():
    assert run(inspect_channel(InspectBot(), -100123)) == "Private"


def test_invite_and_paid_join():
    store = Store()
    store.subs[(10, -100123)] = Sub(10, -100123, 2_000_000_000)
    bot = Bot()
    access = Access(bot, store, 1)
    assert run(access.invite(10, -100123)).startswith("https://")
    name = bot.created[0]["name"]
    request = SimpleNamespace(chat=SimpleNamespace(id=-100123), from_user=SimpleNamespace(id=10), invite_link=SimpleNamespace(name=name))
    run(access._on_join_request(request))
    assert bot.approved == [(-100123, 10)]


def test_unpaid_request_is_declined_and_unknown_link_ignored():
    store, bot = Store(), Bot()
    access = Access(bot, store, 1)
    unknown = SimpleNamespace(chat=SimpleNamespace(id=-100123), from_user=SimpleNamespace(id=10), invite_link=SimpleNamespace(name="manual"))
    run(access._on_join_request(unknown))
    assert not bot.declined
    unpaid = SimpleNamespace(chat=SimpleNamespace(id=-100123), from_user=SimpleNamespace(id=10), invite_link=SimpleNamespace(name="sa:100123:10:test"))
    run(access._on_join_request(unpaid))
    assert bot.declined == [(-100123, 10)]
