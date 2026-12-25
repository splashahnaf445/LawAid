from django.test.runner import DiscoverRunner
from django.db import connection
from django.conf import settings


class LawAidTestRunner(DiscoverRunner):
    """
    Test runner for LawAid's schema-first database architecture.

    Production tables are managed by db/schema.sql, while several Django models
    are intentionally unmanaged. For SQLite tests, expose those models to
    syncdb and build the accounts tables from the *current* model definitions.
    The historical accounts migrations describe an older Django User schema
    (including a plain "password" column), which does not match db_column
    mappings such as User.password -> users.password_hash.
    """

    def setup_databases(self, **kwargs):
        if connection.vendor == "sqlite":
            # The current accounts models are the source of truth for the
            # lightweight SQLite test schema. Avoid replaying stale migrations.
            migration_modules = dict(getattr(settings, "MIGRATION_MODULES", {}))
            migration_modules["accounts"] = None
            migration_modules["lawyers"] = None  # depends on accounts migrations
            settings.MIGRATION_MODULES = migration_modules

            # Schema-first models are unmanaged outside tests. Let syncdb create
            # their SQLite tables from the current model definitions.
            from django.apps import apps
            for model in apps.get_models():
                if not model._meta.managed:
                    model._meta.managed = True

        return super().setup_databases(**kwargs)
