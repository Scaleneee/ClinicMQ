from django.db import migrations, models
from django.db.models import deletion


def preserve_stock(apps, schema_editor):
    Medicine = apps.get_model("pharmacy", "Medicine")
    MedicineBatch = apps.get_model("pharmacy", "MedicineBatch")
    database = schema_editor.connection.alias
    if schema_editor.connection.vendor == "postgresql":
        # Keep concurrent legacy writes out until both columns have been migrated.
        schema_editor.execute(f"LOCK TABLE {schema_editor.quote_name(Medicine._meta.db_table)} IN ACCESS EXCLUSIVE MODE")
    stock = Medicine.objects.using(database).values_list("pk", "quantity", "expiry_date")
    batches = []
    for medicine_id, quantity, expiry_date in stock.iterator(chunk_size=1000):
        batches.append(MedicineBatch(medicine_id=medicine_id, quantity=quantity, expiry_date=expiry_date))
        if len(batches) == 1000:
            MedicineBatch.objects.using(database).bulk_create(batches)
            batches.clear()
    MedicineBatch.objects.using(database).bulk_create(batches)
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [("pharmacy", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="MedicineBatch",
            fields=[
                ("batch_id", models.BigAutoField(primary_key=True, serialize=False)),
                ("quantity", models.PositiveIntegerField()),
                ("expiry_date", models.DateField()),
                ("medicine", models.ForeignKey(
                    on_delete=deletion.CASCADE, related_name="batches", to="pharmacy.medicine",
                )),
            ],
            options={"ordering": ["expiry_date", "batch_id"]},
        ),
        migrations.RunPython(preserve_stock),
        migrations.RemoveField(model_name="medicine", name="quantity"),
        migrations.RemoveField(model_name="medicine", name="expiry_date"),
    ]
