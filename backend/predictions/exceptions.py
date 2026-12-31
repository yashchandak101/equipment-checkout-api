from common.errors import DomainError


class PredictionsAreOff(DomainError):
    code = "predictions_are_off"
    message = "This company doesn't want predictions. An owner can switch them on in the settings."
