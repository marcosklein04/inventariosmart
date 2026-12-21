from django.conf import settings
from django.core.management.commands import migrate


class Command(migrate.Command):
    """`migrate` entra con la dueña de las tablas (DIRECT_URL): app_api no puede cambiarlas."""

    def add_arguments(self, parser):
        super().add_arguments(parser)
        if "duenio" in settings.DATABASES:
            parser.set_defaults(database="duenio")
