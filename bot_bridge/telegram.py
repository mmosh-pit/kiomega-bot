"""One numeric owner, private chat only; tokens and raw failures never logged."""
import time

from .backend import ApiError, request
from .typing_indicator import TypingIndicator


class Telegram:
    def __init__(self, config, state, transport=request):
        self.config, self.state, self.transport = config, state, transport
        self.stopped = False
        self.next_poll = 0
        self.batch = []
        self.typing_indicator = TypingIndicator(self.typing)

    def call(self, method, data, *, timeout=25):
        status, result = self.transport('POST', 'https://api.telegram.org/bot' + self.config.telegram_token + '/' + method,
                                        data, {}, timeout=timeout)
        if status != 200:
            raise ApiError(status)
        return result

    def send(self, message):
        self.stop_typing()
        if self.stopped:
            return
        result = self.call('sendMessage', {'chat_id': int(self.config.owner), 'text': message[:3800]})
        if not result.get('ok'):
            raise ValueError('Telegram delivery failed')

    def typing(self):
        if self.stopped:
            return False
        result = self.call('sendChatAction', {'chat_id': int(self.config.owner), 'action': 'typing'}, timeout=2)
        return bool(result.get('ok'))

    def start_typing(self, deadline):
        if not self.stopped:
            self.typing_indicator.start(deadline)

    def stop_typing(self):
        self.typing_indicator.stop()

    def close(self):
        self.typing_indicator.close()

    def receive(self):
        if self.stopped or self.next_poll > time.monotonic():
            return ''
        if not self.batch:
            self.next_poll = time.monotonic() + 2
            try:
                result = self.call('getUpdates', {'offset': self.state.read()['offset'], 'timeout': 0,
                                                'limit': 20, 'allowed_updates': ['message']})
            except ApiError as exc:
                if exc.status == 409:
                    self.stopped = True
                    self.stop_typing()
                    raise ValueError('Telegram poll conflict; bot polling stopped. Stop other pollers/webhooks first.') from None
                raise
            if not result.get('ok'):
                raise ValueError('Telegram polling failed')
            self.batch.extend(result.get('result') or [])
        while self.batch:
            update = self.batch.pop(0)
            with self.state.edit('telegram_offset') as s:
                s['offset'] = update['update_id'] + 1
            message = update.get('message') or {}
            sender = message.get('from') or {}
            chat = message.get('chat') or {}
            if (str(sender.get('id')) == self.config.owner and chat.get('type') == 'private'
                    and str(chat.get('id')) == self.config.owner and not sender.get('is_bot')):
                return str(message.get('text') or '')[:2500]
        return ''
