import django.utils.timezone
import motor_rag.shared.domain.ids
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='AICall',
            fields=[
                ('id', models.UUIDField(default=motor_rag.shared.domain.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('user_id', models.UUIDField()),
                ('purpose', models.CharField(choices=[('chat.answer', 'chat.answer'), ('chat.rewrite', 'chat.rewrite')], max_length=20)),
                ('model', models.CharField(max_length=80)),
                ('reserved', models.FloatField()),
                ('neurons', models.FloatField(null=True)),
                ('input_tokens', models.PositiveIntegerField(null=True)),
                ('output_tokens', models.PositiveIntegerField(null=True)),
            ],
            options={
                'db_table': 'ai_call',
                'indexes': [models.Index(fields=['created_at'], name='ai_call_day'), models.Index(fields=['user_id', 'created_at'], name='ai_call_person_day')],
                'constraints': [models.CheckConstraint(condition=models.Q(('purpose__in', ['chat.answer', 'chat.rewrite'])), name='ai_call_purpose_valid'), models.CheckConstraint(condition=models.Q(('reserved__gte', 0), models.Q(('neurons__isnull', True), ('neurons__gte', 0), _connector='OR')), name='ai_call_spend_positive'), models.CheckConstraint(condition=models.Q(models.Q(('input_tokens__isnull', True), ('neurons__isnull', True), ('output_tokens__isnull', True)), models.Q(('input_tokens__isnull', False), ('neurons__isnull', False), ('output_tokens__isnull', False)), _connector='OR'), name='ai_call_settled_whole')],
            },
        ),
    ]
