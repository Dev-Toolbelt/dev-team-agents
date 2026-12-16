from dataclasses import dataclass
from http import HTTPStatus


@dataclass(frozen=True)
class User:
    id: int
    active: bool

    def deactivation_status(self):
        return HTTPStatus.CONFLICT if not self.active else HTTPStatus.OK
