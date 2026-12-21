"""Reentrenar la neurona con los votos (ADR 0031).

`abstention_training` guarda cada intento, en cifras. El worker lo hace: lee los votos de
todas las personas, pero solo las columnas que el entrenamiento necesita. Nunca el comentario
de un voto ni quién votó.
"""

import django.db.models.deletion
import motor_rag.shared.domain.ids
from django.conf import settings
from django.db import migrations, models

SQL = """
GRANT SELECT, UPDATE ON abstention_training TO motor_worker;
GRANT SELECT (id, embedding_model, signals, helpful) ON search_feedback TO motor_worker;
-- La retención (ADR 0030) le dio todo `feedback`; le basta con lo que entrena y borra.
REVOKE SELECT ON feedback FROM motor_worker;
GRANT SELECT (message_id, helpful, reason) ON feedback TO motor_worker;
"""

REVERSE = """
REVOKE SELECT (message_id, helpful, reason) ON feedback FROM motor_worker;
GRANT SELECT ON feedback TO motor_worker;
REVOKE SELECT (id, embedding_model, signals, helpful) ON search_feedback FROM motor_worker;
REVOKE SELECT, UPDATE ON abstention_training FROM motor_worker;
"""


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("retrieval", "0003_votes_by_day"),
        ("chat", "0009_retention_worker"),
    ]

    operations = [
        migrations.CreateModel(
            name='AbstentionTraining',
            fields=[
                ('id', models.UUIDField(default=motor_rag.shared.domain.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('embedding_model', models.CharField(max_length=160)),
                ('outcome', models.CharField(choices=[('running', 'Running'), ('activated', 'Activated'), ('kept', 'Kept'), ('not_enough', 'Not Enough'), ('failed', 'Failed')], default='running', max_length=20)),
                ('baseline_examples', models.PositiveIntegerField(default=0)),
                ('vote_examples', models.PositiveIntegerField(default=0)),
                ('validation', models.JSONField(null=True)),
                ('current_auc', models.FloatField(null=True)),
                ('weights', models.JSONField(null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('finished_at', models.DateTimeField(null=True)),
                ('requested_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'abstention_training',
                'indexes': [models.Index(fields=['outcome', '-created_at'], name='abstention_outcome_recent')],
                'constraints': [models.CheckConstraint(condition=models.Q(models.Q(('outcome', 'activated'), _negated=True), ('weights__isnull', False), _connector='OR'), name='abstention_activated_has_weights')],
            },
        ),
        migrations.RunSQL(SQL, REVERSE),
    ]
