from extensions.exceptions.application import ApplicationError


class InvalidPasswordResetToken(ApplicationError):
    type_slug = "invalid-password-reset-token"
    title = "Invalid password reset token"
