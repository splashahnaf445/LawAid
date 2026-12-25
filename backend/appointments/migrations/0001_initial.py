# Initial unmanaged migration mirroring db/schema.sql tables for appointments.
import core.ids
import django.db.models.deletion
import lawyers.fields
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('accounts', '0005_alter_clientprofile_options_and_more'),
        ('lawyers', '0003_align_with_schema_sql'),
    ]

    operations = [
        migrations.CreateModel(
            name='LawyerAvailabilitySlot',
            fields=[
                ('id', models.UUIDField(default=core.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('starts_at', models.DateTimeField()),
                ('ends_at', models.DateTimeField()),
                ('formats', lawyers.fields.ConsultationFormatsField(default='video,audio,chat', max_length=100)),
                ('is_booked', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('lawyer', models.ForeignKey(db_column='lawyer_id', on_delete=django.db.models.deletion.CASCADE, related_name='availability_slots', to='lawyers.lawyerprofile')),
            ],
            options={
                'verbose_name': 'Lawyer Availability Slot',
                'verbose_name_plural': 'Lawyer Availability Slots',
                'db_table': 'lawyer_availability_slots',
                'ordering': ['starts_at'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='Appointment',
            fields=[
                ('id', models.UUIDField(default=core.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('case_id', models.UUIDField(blank=True, db_column='case_id', null=True)),
                ('format', models.CharField(choices=[('video', 'Video Call'), ('audio', 'Audio Call'), ('chat', 'Live Chat'), ('in_person', 'In-Person (Chamber)')], max_length=20)),
                ('status', models.CharField(choices=[('slot_reserved', 'Slot Reserved'), ('payment_pending', 'Payment Pending'), ('awaiting_lawyer', 'Awaiting Lawyer'), ('rescheduled', 'Rescheduled'), ('confirmed', 'Confirmed'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('disputed', 'Disputed'), ('payment_released', 'Payment Released'), ('reviewed', 'Reviewed'), ('closed', 'Closed'), ('cancelled', 'Cancelled'), ('declined', 'Declined'), ('expired', 'Expired'), ('refunded', 'Refunded')], db_index=True, default='slot_reserved', max_length=30)),
                ('scheduled_start', models.DateTimeField()),
                ('scheduled_end', models.DateTimeField()),
                ('issue_summary', models.TextField(blank=True, null=True)),
                ('fee_amount', models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=10)),
                ('is_sos', models.BooleanField(default=False)),
                ('ai_recommended', models.BooleanField(default=False)),
                ('hold_expires_at', models.DateTimeField(blank=True, null=True)),
                ('cancel_reason', models.TextField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('cancelled_by', models.ForeignKey(blank=True, db_column='cancelled_by', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='cancelled_appointments', to=settings.AUTH_USER_MODEL)),
                ('client', models.ForeignKey(db_column='client_id', on_delete=django.db.models.deletion.RESTRICT, related_name='appointments', to='accounts.clientprofile')),
                ('lawyer', models.ForeignKey(db_column='lawyer_id', on_delete=django.db.models.deletion.RESTRICT, related_name='appointments', to='lawyers.lawyerprofile')),
                ('practice_area', models.ForeignKey(blank=True, db_column='practice_area_id', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointments', to='lawyers.practicearea')),
                ('proposed_slot', models.ForeignKey(blank=True, db_column='proposed_slot_id', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='proposed_appointments', to='appointments.lawyeravailabilityslot')),
                ('slot', models.ForeignKey(blank=True, db_column='slot_id', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointments', to='appointments.lawyeravailabilityslot')),
            ],
            options={
                'verbose_name': 'Appointment',
                'verbose_name_plural': 'Appointments',
                'db_table': 'appointments',
                'ordering': ['-scheduled_start'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='AppointmentStatusHistory',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('from_status', models.CharField(blank=True, choices=[('slot_reserved', 'Slot Reserved'), ('payment_pending', 'Payment Pending'), ('awaiting_lawyer', 'Awaiting Lawyer'), ('rescheduled', 'Rescheduled'), ('confirmed', 'Confirmed'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('disputed', 'Disputed'), ('payment_released', 'Payment Released'), ('reviewed', 'Reviewed'), ('closed', 'Closed'), ('cancelled', 'Cancelled'), ('declined', 'Declined'), ('expired', 'Expired'), ('refunded', 'Refunded')], max_length=30, null=True)),
                ('to_status', models.CharField(choices=[('slot_reserved', 'Slot Reserved'), ('payment_pending', 'Payment Pending'), ('awaiting_lawyer', 'Awaiting Lawyer'), ('rescheduled', 'Rescheduled'), ('confirmed', 'Confirmed'), ('in_progress', 'In Progress'), ('completed', 'Completed'), ('disputed', 'Disputed'), ('payment_released', 'Payment Released'), ('reviewed', 'Reviewed'), ('closed', 'Closed'), ('cancelled', 'Cancelled'), ('declined', 'Declined'), ('expired', 'Expired'), ('refunded', 'Refunded')], max_length=30)),
                ('note', models.TextField(blank=True, null=True)),
                ('changed_at', models.DateTimeField(auto_now_add=True)),
                ('appointment', models.ForeignKey(db_column='appointment_id', on_delete=django.db.models.deletion.CASCADE, related_name='status_history', to='appointments.appointment')),
                ('changed_by', models.ForeignKey(blank=True, db_column='changed_by', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='appointment_status_changes', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Appointment Status History',
                'verbose_name_plural': 'Appointment Status History',
                'db_table': 'appointment_status_history',
                'ordering': ['changed_at', 'id'],
                'managed': False,
            },
        ),
    ]
