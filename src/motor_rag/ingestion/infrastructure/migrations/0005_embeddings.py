import django.db.models.deletion
import motor_rag.ingestion.infrastructure.vector
import motor_rag.shared.domain.ids
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ingestion', '0004_chunk_security'),
        ('library', '0006_version_status'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ChunkEmbedding',
            fields=[
                ('id', models.UUIDField(default=motor_rag.shared.domain.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('embedding', motor_rag.ingestion.infrastructure.vector.VectorField(dimensions=1024)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'chunk_embedding',
            },
        ),
        migrations.CreateModel(
            name='EmbeddingModel',
            fields=[
                ('id', models.UUIDField(default=motor_rag.shared.domain.ids.uuid7, editable=False, primary_key=True, serialize=False)),
                ('provider', models.CharField(max_length=32)),
                ('name', models.CharField(max_length=128)),
                ('dimensions', models.PositiveSmallIntegerField()),
                ('is_active', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'embedding_model',
            },
        ),
        migrations.RemoveConstraint(
            model_name='ingestionjob',
            name='ingestion_job_one_open_per_version',
        ),
        migrations.RemoveIndex(
            model_name='ingestionjob',
            name='ingestion_job_open_lease',
        ),
        migrations.AddField(
            model_name='chunk',
            name='content_hash',
            field=models.CharField(default='', max_length=64),
            preserve_default=False,
        ),
        # Los fragmentos existentes reciben su huella. RLS se relaja solo durante el UPDATE:
        # `chunk` no tiene política de escritura y el dueño también está sujeto a ella.
        migrations.RunSQL(
            "ALTER TABLE chunk NO FORCE ROW LEVEL SECURITY;"
            " UPDATE chunk SET content_hash = encode(sha256(convert_to(content, 'UTF8')), 'hex');"
            " ALTER TABLE chunk FORCE ROW LEVEL SECURITY;",
            migrations.RunSQL.noop,
        ),
        migrations.AlterField(
            model_name='ingestionjob',
            name='error_code',
            field=models.CharField(blank=True, choices=[('file_missing', 'file_missing'), ('unreadable_pdf', 'unreadable_pdf'), ('unreadable_docx', 'unreadable_docx'), ('unreadable_text', 'unreadable_text'), ('too_many_attempts', 'too_many_attempts'), ('version_gone', 'version_gone'), ('ai_quota', 'ai_quota'), ('ai_not_configured', 'ai_not_configured'), ('ai_bad_response', 'ai_bad_response')], default='', max_length=24),
        ),
        migrations.AlterField(
            model_name='ingestionjob',
            name='stage',
            field=models.CharField(choices=[('queued', 'queued'), ('validating', 'validating'), ('extracting', 'extracting'), ('chunking', 'chunking'), ('embedding', 'embedding'), ('publishing', 'publishing'), ('indexed', 'indexed'), ('failed', 'failed')], default='queued', max_length=12),
        ),
        migrations.AddIndex(
            model_name='chunk',
            index=models.Index(fields=['content_hash'], name='chunk_content_hash'),
        ),
        migrations.AddIndex(
            model_name='ingestionjob',
            index=models.Index(models.F('lease_until'), condition=models.Q(('stage__in', ['queued', 'chunking', 'embedding', 'extracting', 'publishing', 'validating'])), name='ingestion_job_open_lease'),
        ),
        migrations.AddConstraint(
            model_name='ingestionjob',
            constraint=models.UniqueConstraint(models.F('version'), condition=models.Q(('stage__in', ['queued', 'chunking', 'embedding', 'extracting', 'publishing', 'validating'])), name='ingestion_job_one_open_per_version'),
        ),
        migrations.AddField(
            model_name='chunkembedding',
            name='chunk',
            field=models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='ingestion.chunk'),
        ),
        migrations.AddConstraint(
            model_name='embeddingmodel',
            constraint=models.UniqueConstraint(models.F('provider'), models.F('name'), name='embedding_model_unique'),
        ),
        migrations.AddConstraint(
            model_name='embeddingmodel',
            constraint=models.CheckConstraint(condition=models.Q(('dimensions', 1024)), name='embedding_model_dimensions'),
        ),
        migrations.AddField(
            model_name='chunkembedding',
            name='embedding_model',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='ingestion.embeddingmodel'),
        ),
        migrations.AddConstraint(
            model_name='chunkembedding',
            constraint=models.UniqueConstraint(models.F('chunk'), models.F('embedding_model'), name='chunk_embedding_unique'),
        ),
    ]
