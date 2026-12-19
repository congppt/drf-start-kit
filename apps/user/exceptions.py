from extensions.exceptions.application import ApplicationError


class InvalidCurrentPassword(ApplicationError):
    type_slug = "invalid-current-password"
    title = "Invalid current password"
