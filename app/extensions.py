"""Flask extensions, created here and attached to the app in create_app()."""
from flask_login import LoginManager

login_manager = LoginManager()
login_manager.login_view = "auth.login"          # where anonymous users are sent
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "warning"
# "strong": the session is cancelled if the browser/IP changes mid-session.
login_manager.session_protection = "strong"


@login_manager.user_loader
def load_user(user_id):
    """Called on every request to turn the session's user id into a User.

    Returning None logs the person out: the account was disabled, or the password changed.
    """
    import hmac

    from app.services.auth_service import get_user_by_id
    from app.utils.validators import parse_id

    identifier, _, token = (user_id or "").partition(".")
    user = get_user_by_id(parse_id(identifier) or -1)
    if user is None or not user.is_active:
        return None
    # A changed password changes the token, so old sessions stop working.
    return user if hmac.compare_digest(token, user.session_token()) else None
