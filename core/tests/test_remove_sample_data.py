import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

pytestmark = pytest.mark.django_db


def _seed(tmp_path, settings) -> None:
    settings.LOCAL_PHOTOS_DIR = str(tmp_path / "no-photos")
    with override_settings(DEBUG=True):
        call_command("seed", stdout=io.StringIO())


def test_needs_a_real_super_admin_first(tmp_path, settings):
    _seed(tmp_path, settings)
    with pytest.raises(CommandError, match="createsuperuser"):
        call_command("remove_sample_data", "--confirm", stdout=io.StringIO())


def test_dry_run_changes_nothing(tmp_path, settings):
    from accounts.models import User
    from sponsors.models import Sponsor

    _seed(tmp_path, settings)
    User.objects.create_superuser(email="owner@cocis.test", password="x-Strong-Pass-1")
    before = Sponsor.objects.count()
    call_command("remove_sample_data", stdout=io.StringIO())
    assert Sponsor.objects.count() == before
    assert User.objects.filter(email__endswith="@example.com").exists()


def test_removes_samples_and_keeps_the_real_structure(tmp_path, settings):
    from accounts.models import User
    from core.models import AuditLog
    from elections.models import ElectionPosition
    from events.models import RSVP, Event, EventSeries
    from football.models import Match, Player, Team
    from programme.models import AwardCategory, Nominee, Project
    from sponsors.models import Sponsor, SponsorTier
    from tickets.models import Order, TicketType

    _seed(tmp_path, settings)
    me = User.objects.create_superuser(email="owner@cocis.test", password="x-Strong-Pass-1")
    call_command("remove_sample_data", "--confirm", stdout=io.StringIO())

    assert list(User.objects.all()) == [me]
    assert not Event.objects.filter(title__icontains="sample").exists()
    assert set(Event.objects.values_list("owner", flat=True)) == {me.pk}
    for slug in ("career-fair-2027", "finalists-dinner-2027"):
        assert Event.objects.filter(slug=slug).exists()
    assert Team.objects.count() == 13
    assert not Match.objects.exists() and not Player.objects.exists()
    assert not Sponsor.objects.exists() and SponsorTier.objects.count() == 4
    assert not Project.objects.exists() and not Nominee.objects.exists()
    assert AwardCategory.objects.exists()
    assert not TicketType.objects.exists() and not Order.objects.exists()
    assert not RSVP.objects.exists()
    assert ElectionPosition.objects.exists()
    assert not ElectionPosition.objects.exclude(candidate_names="").exists()
    assert not EventSeries.objects.filter(description__icontains="fictional").exists()
    assert list(AuditLog.objects.values_list("action", flat=True)) == ["site.sample_data_removed"]
