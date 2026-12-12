from django.db import migrations


def retire_treasurer(apps, schema_editor):
    # Tickets and money are handled on Custospark Events (PLAN.md, 2026-12-12). Treasurers keep
    # their Organiser rights: they move to the Organiser group, then the Treasurer group goes.
    Group = apps.get_model("auth", "Group")
    treasurer = Group.objects.filter(name="Treasurer").first()
    if treasurer is None:
        return
    organiser, _ = Group.objects.get_or_create(name="Organiser")
    for user in treasurer.user_set.all():
        user.groups.add(organiser)
    treasurer.delete()


def restore_group(apps, schema_editor):
    apps.get_model("auth", "Group").objects.get_or_create(name="Treasurer")


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_remove_election_officer_and_candidate_flag"),
    ]

    operations = [migrations.RunPython(retire_treasurer, restore_group)]
