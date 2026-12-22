"""Las tablas del admin de Django: app_api las usa para el ingreso y las sesiones.

En una base nueva se crean antes que las de inventario, así que no las alcanza el permiso por
defecto que da 0001. No tienen seguridad por fila: no son de ningún comercio.
"""

from django.db import migrations

PERMISOS = """
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public'
    AND (tablename LIKE 'auth\\_%' OR tablename LIKE 'django\\_%') AND tablename <> 'django_migrations'
  LOOP
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE %I TO app_api', t);
  END LOOP;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("inventario", "0002_tiendas"),
        ("admin", "0003_logentry_add_action_flag_choices"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("sessions", "0001_initial"),
    ]
    operations = [migrations.RunSQL(PERMISOS, migrations.RunSQL.noop)]
