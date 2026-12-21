from extensions.exceptions.application import Forbidden


class AssetNotOwned(Forbidden):
    """The actor tried to claim a file uploaded by another actor.

    ``Forbidden`` keeps HTTP 403 via the handler registry. The asset exists and
    the actor already holds its id, so denying the action — not hiding the row —
    is the accurate answer.
    """

    type_slug = "asset-not-owned"
    title = "Asset not owned"
