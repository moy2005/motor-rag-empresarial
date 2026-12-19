"""Respuesta escrita (ADR 0023): a qué pregunta responde cada mensaje y cómo se generó.

Las respuestas que ya existen responden la pregunta anterior de su conversación. El rol de
migraciones es dueño de la tabla, pero `FORCE` también le aplica RLS: se quita solo durante el
relleno, dentro de la misma transacción.
"""

import django.db.models.deletion
import motor_rag.chat.domain.conversation
from django.db import migrations, models


BACKFILL = """
ALTER TABLE message NO FORCE ROW LEVEL SECURITY;
ALTER TABLE conversation NO FORCE ROW LEVEL SECURITY;
UPDATE message m SET reply_to_id = (
  SELECT q.id FROM message q
  WHERE q.conversation_id = m.conversation_id AND q.role = 'person' AND q.sequence < m.sequence
  ORDER BY q.sequence DESC LIMIT 1
) WHERE m.role = 'assistant';
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE conversation FORCE ROW LEVEL SECURITY;
ALTER TABLE message FORCE ROW LEVEL SECURITY;
"""

SECURITY = """
ALTER TABLE generation_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE generation_run FORCE ROW LEVEL SECURITY;
CREATE POLICY generation_run_owner ON generation_run FOR ALL
  USING (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id))
  WITH CHECK (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id));
"""

REVERSE_SECURITY = """
DROP POLICY generation_run_owner ON generation_run;
ALTER TABLE generation_run NO FORCE ROW LEVEL SECURITY;
ALTER TABLE generation_run DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('ai', '0001_initial'),
        ('chat', '0002_security'),
    ]

    operations = [
        migrations.CreateModel(
            name='GenerationRun',
            fields=[
                ('message', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='+', serialize=False, to='chat.message')),
                ('prompt', models.CharField(max_length=40)),
                ('finish_reason', models.CharField(blank=True, max_length=20)),
                ('first_text_ms', models.PositiveIntegerField(null=True)),
                ('duration_ms', models.PositiveIntegerField()),
            ],
            options={
                'db_table': 'generation_run',
            },
        ),
        migrations.RemoveConstraint(
            model_name='message',
            name='message_answer_fields',
        ),
        migrations.AddField(
            model_name='message',
            name='reply_to',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='chat.message'),
        ),
        migrations.AddField(
            model_name='message',
            name='search_text',
            field=models.TextField(blank=True),
        ),
        migrations.AlterField(
            model_name='message',
            name='mode',
            field=models.CharField(blank=True, choices=[('extractive', 'extractive'), ('written', 'written')], max_length=20),
        ),
        migrations.AlterField(
            model_name='message',
            name='status',
            field=models.CharField(blank=True, choices=[('answered', 'answered'), ('unclear', 'unclear'), ('no_evidence', 'no_evidence'), ('pending', 'pending'), ('writing', 'writing'), ('interrupted', 'interrupted'), ('unverified', 'unverified'), ('limited', 'limited'), ('failed', 'failed')], max_length=20),
        ),
        migrations.RunSQL(BACKFILL, migrations.RunSQL.noop),
        migrations.AddConstraint(
            model_name='message',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('mode', ''), ('reply_to__isnull', True), ('role', motor_rag.chat.domain.conversation.Role['PERSON']), ('status', '')), models.Q(('mode__in', ['extractive', 'written']), ('reply_to__isnull', False), ('role', motor_rag.chat.domain.conversation.Role['ASSISTANT']), ('search_text', ''), ('status__in', ['answered', 'unclear', 'no_evidence', 'pending', 'writing', 'interrupted', 'unverified', 'limited', 'failed'])), _connector='OR'), name='message_answer_fields'),
        ),
        migrations.AddField(
            model_name='generationrun',
            name='call',
            field=models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='ai.aicall'),
        ),
        migrations.RunSQL(SECURITY, REVERSE_SECURITY),
    ]
