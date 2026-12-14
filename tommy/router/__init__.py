"""Intent routing: fast-path rules first, Claude for everything else."""

from tommy.router.rules import Route, route

__all__ = ["Route", "route"]
