"""Load the site's written copy: the About story, series and event write-ups, FAQs and a few
factual notices (user request 2026-12-10: "more wording, more depth").

Only true, evergreen text: what each event is, who it is for and how to take part. No
invented history, quotes, numbers or people. Safe to run more than once: write-ups are
overwritten (edit them in the admin afterwards, and don't re-run if you have); FAQs and
notices are only added when missing.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

SITE_ABOUT = """\
CoCIS Connect is the events home of the College of Computing and Information Sciences at \
Makerere University. Career talks, hackathons, socials, guild meetings, the football \
tournament, student elections and Career Week all live here, in one calendar that anyone can \
open on a phone.

It started with a simple problem. Good things happen at CoCIS every semester, but news of them \
is scattered across WhatsApp groups, notice boards and word of mouth. Students miss events \
they would have loved, and the companies and alumni who want to support the college can't see \
what is going on. One public place, kept up to date by the people running the events, fixes \
that.

Every event here is published by a student committee and checked by an approver from the \
college before it goes live. Visitors never need an account: you can browse, RSVP, buy a \
ticket or ask to exhibit without signing up. Tickets for paid events are sold through our ticketing \
partner, right on the event page. Committees sign in to post their events and updates, see who \
is coming and share the photos afterwards.

The site belongs to the students. Each graduating class looks after it for a year and hands it \
on to the next, so the calendar, the photos and the record of winners keep growing from one \
class to the next."""

SERIES_ABOUT = {
    "career-week-2027": """\
Career Week is where four years at CoCIS meet the world of work. It brings the Class of \
2027's two biggest moments into one programme: the Career Fair on Thursday 18 March, where \
finalists show what they have built, and the CoCIS Dinner on Saturday 20 \
March, where the class celebrates and meets the people it will work with.

At the Fair, final-year teams from every programme set up their projects for anyone to see \
and try, and selected teams pitch to a panel from industry. Employers exhibit, talk to \
students about internships and graduate roles, and see first-hand what CoCIS graduates can do.

Two days later the class dresses up for the Dinner at Arirang Hotel in Kampala: a red carpet, \
dinner, the Class of 2027 awards, including prizes for the best project and the best pitch \
from the Fair, and time to connect with guests from industry.

The week is organised by the CoCIS Organising Committee and paid for by the class's own \
contributions together with sponsors and well-wishers. Everything you need is on these pages: \
the programme, tickets, the projects and ways to support.""",
    "football-2026": """\
The CoCIS Football Tournament puts every course and year of study on the pitch. Each \
programme fields one team per year: Software Engineering years 1 to 4, and Information \
Systems and Technology, Computer Science and Library and Information Science years 1 to 3. \
Thirteen teams, one trophy, and a chance for first-years to take on the finalists.

The teams play in four groups. The top two in each group go through to the quarter-finals, \
then the semi-finals, the third-place match and the final. Matches are seven-a-side with two \
halves of twenty minutes.

Everything updates here as the games are played: fixtures, live scores, the group tables, top \
scorers and the knockout bracket. Come and support your programme, and bring your loudest \
classmates.""",
    "decides-2026": """\
CoCIS Decides is the season when CoCIS students choose who will lead them for the coming year. \
This year students elect the CoCIS Students' President, the Vice President and the General \
Secretary.

The season runs in stages: nominations, approval of candidates by the electoral commission, \
campaigning, a public debate for the presidential candidates, and polling day. The dates, the \
positions and the approved candidates are published here as each stage opens.

Voting is in person on polling day and is run by the electoral commission. Only the \
commission announces the official results; once it does, they are linked from this page. \
Election pages carry no sponsors or advertising.""",
}

EVENT_BODY = {
    "career-fair-2027": """\
The Career Fair is the Class of 2027's showcase. Final-year teams from Computer Science, \
Software Engineering, Information Technology, Information Systems and Technology, Library and \
Information Science, and Records and Archives Management bring the projects they have spent \
their final year building and set them up for anyone to see and try.

During the day, selected teams pitch to a panel from industry: a few minutes to explain the \
problem, show the solution and answer hard questions. The strongest projects and pitches are \
in the running for the awards at the CoCIS Dinner two days later.

Employers and organisations exhibit alongside the students. It is a chance to meet the people \
behind the projects, talk about internships and graduate roles, and spot talent early.

Entry is free and open to all CoCIS students, lecturers, sponsors and industry guests. Come for \
an hour or stay all day.""",
    "finalists-dinner-2027": """\
The CoCIS Dinner is the Class of 2027's night. After years of lectures, labs, deadlines \
and group projects, the class comes together at Arirang Hotel in Kampala to celebrate how far \
it has come.

The evening opens with the red carpet and photos, followed by cocktails, dinner and the \
awards. The awards honour the best final-year project and the best pitch from the Career Fair, \
the boldest new idea, and the classmate who did most to lead and serve the class.

It is also a night to connect with industry: guests from companies and organisations join the class at the \
tables, so the conversations started at the Fair can carry on over dinner. The night ends with \
music and dancing.

Tickets are sold on this page through our ticketing partner once sales open.""",
    "football-tournament-2026": """\
Thirteen teams, one for each programme and year of study, play for the CoCIS trophy. Group \
games come first; the top two in each group reach the quarter-finals, followed by the \
semi-finals, the third-place match and the final.

Fixtures, live scores, tables and top scorers are on the tournament page and update as the \
matches are played.""",
    "presidential-debate-2026": """\
The candidates for CoCIS Students' President take the stage to explain their plans and answer \
questions from students. It is the one time in the campaign when all of them face the same \
questions in the same room.

Come with your questions, listen to every candidate and make up your own mind before polling \
day.""",
    "cocis-decides-2026": """\
Polling day for CoCIS Decides. Vote in person at the polling station; bring your student ID.

Voting is run by the electoral commission, and only the commission announces the official \
results.""",
    "ict-symposium-2025": """\
The ICT Symposium brought students, lecturers and guests together for a day of talks and \
panel discussions on technology and its role in Uganda's development.

Speakers took the podium in turn, a panel shared their experience and took questions from the \
floor, and the day ended with time to meet and talk. The photos below capture the day.""",
}

# (series slug or None for the About page, question, answer)
QUESTIONS: list[tuple[str | None, str, str]] = [
    (None, "Do I need an account to use the site?",
     "No. Anyone can browse events, RSVP, buy a ticket or ask to exhibit without signing up. "
     "Accounts are for committee members who publish and run events."),
    (None, "How do I get my event on the site?",
     "Ask the site's Super-admin to give you an organiser role. You can then create your event "
     "as a draft and submit it. An approver from the college checks it and publishes it, and "
     "you get an email at each step."),
    (None, "Who sells the tickets?",
     "Tickets for paid events are sold by our ticketing partner on their own website: the "
     "ticket buttons take you there. They take the payment, send your ticket and answer "
     "questions about it."),
    (None, "What do you do with my personal details?",
     "We ask only for what we need to run the event, such as your name and email for an RSVP, "
     "and keep it only as long as needed. The privacy notice explains everything, including how "
     "to ask for your data to be removed."),
    ("career-week-2027", "Who can come to the Career Fair?",
     "Everyone. The Fair is free and open to all CoCIS students, lecturers, sponsors and "
     "industry guests."),
    ("career-week-2027", "Who can come to the CoCIS Dinner?",
     "The Dinner is for the Class of 2027 and their guests, with invited guests from industry. "
     "Everyone needs a ticket, sold on the Dinner page once sales open."),
    ("career-week-2027", "How do I get my project into the Fair?",
     "Submit your project from the Career Fair page once submissions open: a summary, a photo "
     "and links to a demo or code. The organisers review every entry before it appears."),
    ("career-week-2027", "My organisation would like to exhibit. How?",
     "Exhibiting is free. Use \"Ask to exhibit\" on the Get involved page and the committee will "
     "reply by email."),
    ("career-week-2027", "How else can I support the week?",
     "Organisations that would like to support the week can contact the committee by email."),
    ("decides-2026", "Who can vote?",
     "CoCIS students. The electoral commission publishes the full rules on eligibility."),
    ("decides-2026", "How do I stand for a position?",
     "Watch for nominations to open, then follow the electoral commission's instructions for "
     "submitting your nomination. Candidates appear here once the commission approves them."),
    ("decides-2026", "Can I vote online?",
     "No. Voting is in person on polling day. This site only shares information about the "
     "elections."),
]  # fmt: skip

# FAQs that described our own ticket sales, retired when the ticketing partner took over
# (Dec 2026). Removed by question text, so a committee's own FAQs are never touched.
RETIRED_QUESTIONS = (
    "I bought a ticket. Where is it?",
    "Can I pay for my Dinner ticket in installments?",
)
RETIRED_NOTICES = ("Support the Class of 2027",)
# (question, old answer, new answer): updated only if nobody has edited the old answer.
REWORDED = [
    ("Do I need an account to use the site?",
     "No. Anyone can browse events, buy a ticket, RSVP, donate or ask to exhibit without signing "
     "up. Accounts are for committee members who publish and run events.",
     QUESTIONS[0][2]),
    ("What do you do with my personal details?",
     "We ask only for what we need to run the event, such as your name and email for a ticket, "
     "and keep it only as long as needed. The privacy notice explains everything, including how "
     "to ask for your data to be removed.",
     QUESTIONS[3][2]),
    # Donations removed (2026-12-12).
    ("Do I need an account to use the site?",
     "No. Anyone can browse events, RSVP, donate or ask to exhibit without signing up. "
     "Accounts are for committee members who publish and run events.",
     QUESTIONS[0][2]),
    ("Who sells the tickets?",
     "Tickets for paid events are sold by our ticketing partner, whose ticket module appears on "
     "the event page. They take the payment, send your ticket and answer questions about it.",
     QUESTIONS[2][2]),
    ("How else can I support the week?",
     "Alumni, parents and friends can donate any amount from UGX 5,000 by Mobile Money or card. "
     "Organisations that would like to support the week can contact the committee by email.",
     QUESTIONS[8][2]),
]  # fmt: skip

# (event slug, title, body, pinned): factual notices from the committee, in the order
# they show on Home (first = the lead story).
NOTICES: list[tuple[str, str, str, bool]] = [
    ("career-fair-2027", "Career Week 2027 dates are set",
     "The Career Fair is on Thursday 18 March 2027 at CoCIS, Makerere University, and the "
     "CoCIS Dinner follows on Saturday 20 March at Arirang Hotel, "
     "Kampala. Save both dates.", True),
    ("career-fair-2027", "Organisations: exhibit at the Career Fair",
     "Meet the Class of 2027, see their projects and talk to them about internships and "
     "graduate roles. Exhibiting is free: use \"Ask to exhibit\" on the Get involved page.", True),
    ("career-fair-2027", "Finalists: add your project to the Fair",
     "Project submissions open on the Career Fair page: a summary, a photo and links to a demo "
     "or code. The organisers review every entry before it appears on the site.", True),
    ("finalists-dinner-2027", "The CoCIS Dinner is on 20 March 2027",
     "An awards night for the Class of 2027 at Arirang Hotel, Kampala, with guests from "
     "industry. Tickets will be sold on the Dinner page through our ticketing partner.", True),
    ("career-fair-2027", "Partner with Career Week 2027",
     "Organisations can support the Career Fair and the CoCIS Dinner as a partner. The "
     "partnership levels and what each includes are on the Partners page.", True),
    ("ict-symposium-2025", "Photos from the ICT Symposium 2025",
     "The photo gallery from the ICT Symposium is now on the event page.", True),
    ("presidential-debate-2026", "Come to the presidential debate",
     "The candidates for CoCIS Students' President answer questions from students. Bring your "
     "questions; details are on the event page.", True),
]  # fmt: skip


# (title, old body): notices reworded when student accounts were removed (Dec 2026). Updated
# only if nobody has edited the old text; pinned so they show on Home.
NOTICE_REWORDED = [
    ("Finalists: add your project to the Fair",
     "Sign in and submit your project from the Career Fair page. The organisers review every "
     "entry before it appears on the site."),
]  # fmt: skip


# The Dinner was renamed "CoCIS Dinner" (user, 10 Dec 2026). Old texts are renamed in place so
# re-running never duplicates them; a committee's own edits are left alone.
RENAMED_QUESTIONS = [
    ("Who can come to the Finalists' Dinner?", "Who can come to the CoCIS Dinner?")
]
RENAMED_NOTICES = [
    ("The Finalists' Dinner is on 20 March 2027", "The CoCIS Dinner is on 20 March 2027")
]
OLD_DINNER_TITLE = "Finalists' Dinner and Industry Connect 2027"
DINNER_TITLE = "CoCIS Dinner 2027"
DINNER_NOTICE_BODY = (
    "The Career Fair is on Thursday 18 March 2027 at CoCIS, Makerere University, and the "
    "Finalists' Dinner and Industry Connect follows on Saturday 20 March at Arirang Hotel, "
    "Kampala. Save both dates."
)


class Command(BaseCommand):
    help = "Load the site's written copy (About, write-ups, FAQs, notices)."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        from core.models import Question, SiteSettings
        from events.models import Announcement, Event, EventSeries

        site = SiteSettings.load()
        site.about = SITE_ABOUT
        site.save(update_fields=["about"])
        for slug, text in SERIES_ABOUT.items():
            EventSeries.objects.filter(slug=slug).update(about=text)
        for slug, text in EVENT_BODY.items():
            Event.objects.filter(slug=slug).update(body=text)
        Event.objects.filter(slug="finalists-dinner-2027", title=OLD_DINNER_TITLE).update(
            title=DINNER_TITLE
        )
        for old, new in RENAMED_QUESTIONS:
            Question.objects.filter(question=old).update(question=new)
        for old, new in RENAMED_NOTICES:
            Announcement.objects.filter(title=old).update(title=new)
        dates = next(n for n in NOTICES if n[1] == "Career Week 2027 dates are set")
        Announcement.objects.filter(title=dates[1], body=DINNER_NOTICE_BODY).update(body=dates[2])
        Question.objects.filter(question__in=RETIRED_QUESTIONS).delete()
        # Donations were removed (2026-12-12): take down the notice that pointed to them.
        Announcement.objects.filter(title__in=RETIRED_NOTICES).delete()
        for question, old, new in REWORDED:
            Question.objects.filter(question=question, answer=old).update(answer=new)
        added = 0
        for order, (slug, question, answer) in enumerate(QUESTIONS):
            series = EventSeries.objects.filter(slug=slug).first() if slug else None
            if slug and series is None:
                continue
            _, created = Question.objects.get_or_create(
                series=series, question=question, defaults={"answer": answer, "order": order}
            )
            added += created
        notices = 0
        new_text = {title: (body, pinned) for _, title, body, pinned in NOTICES}
        for title, old in NOTICE_REWORDED:
            body, pinned = new_text[title]
            Announcement.objects.filter(title=title, body=old).update(body=body, pinned=pinned)
        now = timezone.now()
        for position, (slug, title, body, pinned) in enumerate(NOTICES):
            event = Event.objects.filter(slug=slug).first()
            if event is None or Announcement.objects.filter(event=event, title=title).exists():
                continue
            # Newest first on Home: the list's first notice gets the latest time.
            Announcement.objects.create(
                event=event,
                title=title,
                body=body,
                pinned=pinned,
                published_at=now - timedelta(minutes=position),
            )
            notices += 1
        self.stdout.write(
            self.style.SUCCESS(f"Copy loaded: {added} new FAQs, {notices} new notices.")
        )
