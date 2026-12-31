from common.errors import DomainError


class SpotTaken(DomainError):
    code = "spot_taken"
    message = "Something else hangs there."


class NoSuchSpot(DomainError):
    code = "no_such_spot"
    message = "This rack isn't that large."


class StoreroomInUse(DomainError):
    code = "storeroom_in_use"
    message = "There are racks already."
