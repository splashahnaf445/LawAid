from django.db import models


class NotifChannelsField(models.CharField):
    """
    Python side: a comma-separated string, e.g. 'sms,whatsapp'.
    PostgreSQL side (db/schema.sql): notif_channel[], e.g. '{sms,whatsapp}'.

    Mirrors lawyers.fields.ConsultationFormatsField so both PostgreSQL
    enum arrays and SQLite fallback tests work cleanly.
    """

    def db_type(self, connection):
        if connection.vendor == 'postgresql':
            return 'notif_channel[]'
        return super().db_type(connection)

    def get_db_prep_value(self, value, connection, prepared=False):
        if isinstance(value, (list, tuple)):
            value = ','.join(str(v).strip() for v in value if str(v).strip())
        value = super().get_db_prep_value(value, connection, prepared)
        if connection.vendor == 'postgresql' and isinstance(value, str):
            items = [v.strip() for v in value.strip('{}').split(',') if v.strip()]
            return '{' + ','.join(items) + '}'
        return value

    def from_db_value(self, value, expression, connection):
        if isinstance(value, (list, tuple)):
            return ','.join(value)
        if isinstance(value, str) and value.startswith('{'):
            return value.strip('{}')
        return value
