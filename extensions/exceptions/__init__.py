"""Exception package.

Application / presentation types — import the submodule explicitly::

    from extensions.exceptions.application import ApplicationError, Conflict, ...
    from extensions.exceptions.presentation import ValidationError

Registry (re-exported here for ``AppConfig.ready``)::

    from extensions.exceptions import register_problem

Settings: ``extensions.exceptions.handler.exception_handler``.
"""

from .handler import register_problem

__all__ = ["register_problem"]
