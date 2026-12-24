"""
Initial migration for appointments app (SYS-90).

db/schema.sql owns the DDL for the live PostgreSQL 'lawaid' schema.
On a schema.sql database, mark this migration applied with:
    python manage.py migrate appointments --fake

This migration mirrors lawyers/migrations/0003_align_with_schema_sql.py:
`formats` is created as varchar(100) for migration-built test databases
(where PostgreSQL custom enum type `consultation_format[]` is not installed),
while Django's model state uses ConsultationFormatsField to match the real
PostgreSQL schema.
"""
from decimal import Decimal

import core.ids
import django.db.models.deletion
import lawyers.fields
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('accounts', '0005_alter_clientprofile_options_and_more'),
        ('lawyers', '0003_align_with_schema_sql'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AvailabilitySlot',
            fields=[
                ('id', models.UUIDField(default=core.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('starts_at', models.DateTimeField()),
                ('ends_at', models.DateTimeField()),
                ('formats', models.CharField(default='video,audio,chat', max_length=100)),
                ('is_booked', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('lawyer', models.ForeignKey(db_column='lawyer_id', on_delete=django.db.models.deletion.CASCADE, related_name='availability_slots', to='lawyers.lawyerprofile')),
            ],
            options={
                'verbose_name': 'Availability Slot',
                'verbose_name_plural': 'Availability Slots',
                'db_table': 'lawyer_availability_slots',
                'ordering': ['starts_at'],
            },
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AlterField(
                    model_name='availabilityslot',
                    name='formats',
                    field=lawyers.fields.ConsultationFormatsField(default='video,audio,chat', max_length=100),
                ),
            ],
        ),
        migrations.CreateModel(
            name='Appointment',
            fields=[
                ('id', models.UUIDField(default=core.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('case_id', models.UUIDField(blank=True, db_column='case_id', null=True)),
                ('format', models.CharField(choices=[('video', 'Video'), ('audio', 'Audio'), ('chat', 'Chat'), ('in_person', 'In Person')], db_column='format', max_length=20)),
                ('status', models.CharField(choices=[('slot_reserved', 'Slot Reserved'), ('payment_pending', 'Payment Pending'), ('awaiting_lawyer', 'Awaiting Lawyer'), ('rescheduled', 'Rescheduled'), ('confirmed', 'Confirmed'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('disputed', 'Disputed'), ('payment_released', 'Payment Released'), ('reviewed', 'Reviewed'), ('closed', 'Closed'), ('cancelled', 'Cancelled'), ('declined', 'Declined'), ('expired', 'Expired'), ('refunded', 'Refunded')], db_column='status', default='slot_reserved', max_length=20)),
                ('scheduled_start', models.DateTimeField()),
                ('scheduled_end', models.DateTimeField()),
                ('issue_summary', models.TextField(blank=True, null=True)),
                ('fee_amount', models.DecimalField(db_column='fee_amount', decimal_places=2, default=Decimal('0.00'), max_digits=10)),
                ('is_free', models.GeneratedField(db_persist=True, expression=models.ExpressionWrapper(models.Q(('fee_amount', Decimal('0.00'))), output_field=models.BooleanField()), output_field=models.BooleanField())),
                ('is_sos', models.BooleanField(db_column='is_sos', default=False)),
                ('ai_recommended', models.BooleanField(db_column='ai_recommended', default=False)),
                ('hold_expires_at', models.DateTimeField(blank=True, null=True)),
                ('cancel_reason', models.TextField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('cancelled_by', models.ForeignKey(blank=True, db_column='cancelled_by', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='cancelled_appointments', to=settings.AUTH_USER_MODEL)),
                ('client', models.ForeignKey(db_column='client_id', on_delete=django.db.models.deletion.PROTECT, related_name='appointments', to='accounts.clientprofile')),
                ('lawyer', models.ForeignKey(db_column='lawyer_id', on_delete=django.db.models.deletion.PROTECT, related_name='appointments', to='lawyers.lawyerprofile')),
                ('practice_area', models.ForeignKey(blank=True, db_column='practice_area_id', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointments', to='lawyers.practicearea')),
                ('proposed_slot', models.ForeignKey(blank=True, db_column='proposed_slot_id', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='proposed_appointments', to='appointments.availabilityslot')),
                ('slot', models.ForeignKey(blank=True, db_column='slot_id', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointments', to='appointments.availabilityslot')),
            ],
            options={
                'verbose_name': 'Appointment',
                'verbose_name_plural': 'Appointments',
                'db_table': 'appointments',
                'ordering': ['-scheduled_start'],
            },
        ),
        migrations.CreateModel(
            name='AppointmentStatusHistory',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('from_status', models.CharField(blank=True, choices=[('slot_reserved', 'Slot Reserved'), ('payment_pending', 'Payment Pending'), ('awaiting_lawyer', 'Awaiting Lawyer'), ('rescheduled', 'Rescheduled'), ('confirmed', 'Confirmed'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('disputed', 'Disputed'), ('payment_released', 'Payment Released'), ('reviewed', 'Reviewed'), ('closed', 'Closed'), ('cancelled', 'Cancelled'), ('declined', 'Declined'), ('expired', 'Expired'), ('refunded', 'Refunded')], max_length=20, null=True)),
                ('to_status', models.CharField(choices=[('slot_reserved', 'Slot Reserved'), ('payment_pending', 'Payment Pending'), ('awaiting_lawyer', 'Awaiting Lawyer'), ('rescheduled', 'Rescheduled'), ('confirmed', 'Confirmed'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('disputed', 'Disputed'), ('payment_released', 'Payment Released'), ('reviewed', 'Reviewed'), ('closed', 'Closed'), ('cancelled', 'Cancelled'), ('declined', 'Declined'), ('expired', 'Expired'), ('refunded', 'Refunded')], max_length=20)),
                ('note', models.TextField(blank=True, null=True)),
                ('changed_at', models.DateTimeField(auto_now_add=True)),
                ('appointment', models.ForeignKey(db_column='appointment_id', on_delete=django.db.models.deletion.CASCADE, related_name='status_history', to='appointments.appointment')),
                ('changed_by', models.ForeignKey(blank=True, db_column='changed_by', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointment_status_changes', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Appointment Status History',
                'verbose_name_plural': 'Appointment Status Histories',
                'db_table': 'appointment_status_history',
                'ordering': ['changed_at'],
            },
        ),
        migrations.CreateModel(
            name='ConsultationSession',
            fields=[
                ('id', models.UUIDField(default=core.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('room_id', models.TextField(unique=True)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('ended_at', models.DateTimeField(blank=True, null=True)),
                ('lawyer_notes', models.TextField(blank=True, null=True)),
                ('appointment', models.OneToOneField(db_column='appointment_id', on_delete=django.db.models.deletion.CASCADE, related_name='session', to='appointments.appointment')),
            ],
            options={
                'verbose_name': 'Consultation Session',
                'verbose_name_plural': 'Consultation Sessions',
                'db_table': 'consultation_sessions',
            },
        ),
        migrations.AlterModelOptions(
            name='appointment',
            options={'managed': False, 'ordering': ['-scheduled_start'], 'verbose_name': 'Appointment', 'verbose_name_plural': 'Appointments'},
        ),
        migrations.AlterModelOptions(
            name='appointmentstatushistory',
            options={'managed': False, 'ordering': ['changed_at'], 'verbose_name': 'Appointment Status History', 'verbose_name_plural': 'Appointment Status Histories'},
        ),
        migrations.AlterModelOptions(
            name='availabilityslot',
            options={'managed': False, 'ordering': ['starts_at'], 'verbose_name': 'Availability Slot', 'verbose_name_plural': 'Availability Slots'},
        ),
        migrations.AlterModelOptions(
            name='consultationsession',
            options={'managed': False, 'verbose_name': 'Consultation Session', 'verbose_name_plural': 'Consultation Sessions'},
        ),
    ]
