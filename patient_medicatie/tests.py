from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from .models import Afspraak, Arts, Medicatie, Patient, Recept, Werkdag


# ── shared test data ────────────────────────────────────────────────────
class BaseTestCase(TestCase):
    def setUp(self):
        self.patient = Patient.objects.create(
            naam='Jan Jansen', geboortedatum=date(1990, 1, 1))
        self.medicatie = Medicatie.objects.create(naam='Paracetamol')
        self.arts = Arts.objects.create(naam='Dr. Smith')
        # Arts works Monday (0) and Tuesday (1)
        Werkdag.objects.create(arts=self.arts, dag_van_de_week=0)
        Werkdag.objects.create(arts=self.arts, dag_van_de_week=1)


# ── Recept: overlappende periodes ────────────────────────────────────────
class ReceptOverlapTests(BaseTestCase):

    def _maak_recept(self, start, eind=None):
        return Recept(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=start, eind_datum=eind,
        )

    def test_eind_datum_voor_start_datum_raises(self):
        """Einddatum mag niet voor de startdatum liggen."""
        r = self._maak_recept(date(2025, 3, 1), date(2025, 2, 1))
        with self.assertRaises(ValidationError):
            r.save()

    def test_niet_overlappende_recepten_slagen(self):
        """Twee recepten voor dezelfde patient + medicatie mogen niet overlappen."""
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 3, 31))
        r = self._maak_recept(date(2025, 4, 1), date(2025, 6, 30))
        r.save()
        self.assertEqual(Recept.objects.count(), 2)

    def test_overlappende_periodes_raises(self):
        """Tweede recept dat overlapt met bestaand recept wordt geweigerd."""
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 6, 30))
        r = self._maak_recept(date(2025, 3, 1), date(2025, 9, 1))
        with self.assertRaises(ValidationError):
            r.save()

    def test_open_eind_overlapt_met_bestaand_raises(self):
        """Open-ended recept dat start tijdens een bestaand recept wordt geweigerd."""
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 6, 30))
        r = self._maak_recept(date(2025, 5, 1))  # open-ended, starts during existing
        with self.assertRaises(ValidationError):
            r.save()

    def test_twee_open_eind_recepten_raises(self):
        """Twee open-ended recepten voor dezelfde patient + medicatie overlappen altijd."""
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=None)
        r = self._maak_recept(date(2025, 6, 1))
        with self.assertRaises(ValidationError):
            r.save()

    def test_andere_patient_geen_conflict(self):
        """Overlappende periode voor een andere patient is toegestaan."""
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 6, 30))
        andere_patient = Patient.objects.create(
            naam='Piet Pietersen', geboortedatum=date(1985, 5, 15))
        r = Recept(
            patient=andere_patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 6, 30))
        r.save()
        self.assertEqual(Recept.objects.count(), 2)

    def test_andere_medicatie_geen_conflict(self):
        """Overlappende periode voor een andere medicatie is toegestaan."""
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 6, 30))
        andere_medicatie = Medicatie.objects.create(naam='Ibuprofen')
        r = Recept(
            patient=self.patient, medicatie=andere_medicatie, arts=self.arts,
            dosering='200mg', start_datum=date(2025, 1, 1), eind_datum=date(2025, 6, 30))
        r.save()
        self.assertEqual(Recept.objects.count(), 2)


# ── Werkdag: unieke werkdag per arts ─────────────────────────────────────
class WerkdagUniqueTests(BaseTestCase):

    def test_duplicate_werkdag_raises(self):
        """Een arts kan dezelfde werkdag niet twee keer registreren."""
        with self.assertRaises(IntegrityError):
            # Maandag (0) already created in setUp
            Werkdag.objects.create(arts=self.arts, dag_van_de_week=0)

    def test_nieuwe_werkdag_slaagt(self):
        """Een arts kan dezelfde werkdag niet twee keer registreren."""
        # checkt of nieuwe werkdag is aangemaakt
        Werkdag.objects.create(arts=self.arts, dag_van_de_week=3)
        self.assertEqual(Werkdag.objects.count(), 3)


# ── Afspraak: moet op werkdag van arts vallen ─────────────────────────────
class AfspraakWerkdagTests(BaseTestCase):

    def test_afspraak_op_niet_werkdag_raises(self):
        """Afspraak op een dag waarop de arts niet werkt wordt geweigerd."""
        # 2025-01-01 = Wednesday (weekday 2), arts works Mon/Tue only
        woensdag = date(2025, 1, 1)
        self.assertEqual(woensdag.weekday(), 2)
        with self.assertRaises(ValidationError):
            Afspraak.objects.create(
                patient=self.patient, arts=self.arts, datum=woensdag)

    def test_afspraak_op_werkdag_slaagt(self):
        """Afspraak op een geldige werkdag van de arts slaagt."""
        # 2025-01-06 = Monday (weekday 0)
        maandag = date(2025, 1, 6)
        self.assertEqual(maandag.weekday(), 0)
        afspraak = Afspraak.objects.create(
            patient=self.patient, arts=self.arts, datum=maandag)
        self.assertEqual(afspraak.datum, maandag)


# ── Afspraak: één afspraak per arts per dag ───────────────────────────────
class AfspraakUniekeDagTests(BaseTestCase):

    def test_twee_afspraken_zelfde_dag_zelfde_arts_raises(self):
        """Een arts kan niet twee afspraken op dezelfde dag hebben."""
        andere_patient = Patient.objects.create(
            naam='Piet Pietersen', geboortedatum=date(1985, 5, 15))
        maandag = date(2025, 1, 6)  # Monday
        Afspraak.objects.create(
            patient=self.patient, arts=self.arts, datum=maandag)
        with self.assertRaises(ValidationError):
            Afspraak.objects.create(
                patient=andere_patient, arts=self.arts, datum=maandag)

    def test_zelfde_dag_andere_arts_slaagt(self):
        """Twee verschillende artsen mogen wel op dezelfde dag een afspraak hebben."""
        andere_arts = Arts.objects.create(naam='Dr. Jones')
        Werkdag.objects.create(arts=andere_arts, dag_van_de_week=0)  # Monday
        maandag = date(2025, 1, 6)
        Afspraak.objects.create(
            patient=self.patient, arts=self.arts, datum=maandag)
        afspraak2 = Afspraak.objects.create(
            patient=self.patient, arts=andere_arts, datum=maandag)
        self.assertEqual(afspraak2.datum, maandag)


# ── Signal: controleafspraak na 4 weken ──────────────────────────────────
class SignaalAfspraakTests(BaseTestCase):
    # start_datum = Monday 2025-01-06
    # 4 weeks later = Monday 2025-02-03
    START = date(2025, 1, 6)

    def _maak_recept(self):
        return Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=self.START, eind_datum=date(2025, 6, 30))

    def test_afspraak_automatisch_aangemaakt(self):
        """Na aanmaken van een recept wordt automatisch een afspraak gepland."""
        self._maak_recept()
        self.assertEqual(Afspraak.objects.count(), 1)

    def test_afspraak_valt_op_werkdag(self):
        """De automatisch geplande afspraak valt op een werkdag van de arts."""
        self._maak_recept()
        afspraak = Afspraak.objects.first()
        self.assertIn(afspraak.datum.weekday(), self.arts.werkdag_nummers())

    def test_afspraak_minimaal_4_weken_na_start(self):
        """De afspraak wordt gepland op of na startdatum + 4 weken."""
        self._maak_recept()
        afspraak = Afspraak.objects.first()
        self.assertGreaterEqual(afspraak.datum, self.START + timedelta(weeks=4))

    def test_afspraak_gekoppeld_aan_recept_en_patient(self):
        """De afspraak is gekoppeld aan het recept en de juiste patient."""
        recept = self._maak_recept()
        afspraak = Afspraak.objects.first()
        self.assertEqual(afspraak.recept, recept)
        self.assertEqual(afspraak.patient, self.patient)
        self.assertEqual(afspraak.arts, self.arts)

    def test_update_recept_geen_nieuwe_afspraak(self):
        """Updaten van een recept plant geen nieuwe afspraak."""
        recept = self._maak_recept()
        self.assertEqual(Afspraak.objects.count(), 1)
        recept.dosering = '1000mg'
        recept.save()
        self.assertEqual(Afspraak.objects.count(), 1)

    def test_geen_afspraak_zonder_werkdagen(self):
        """Als de arts geen werkdagen heeft wordt er geen afspraak gepland."""
        arts_zonder_werkdagen = Arts.objects.create(naam='Dr. No Schedule')
        Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie,
            arts=arts_zonder_werkdagen,
            dosering='500mg', start_datum=self.START, eind_datum=date(2025, 6, 30))
        self.assertEqual(Afspraak.objects.count(), 0)

    def test_dag_bezet_plant_op_volgende_werkdag(self):
        """Als de eerste kandidaatdag bezet is, wordt de eerstvolgende werkdag gekozen."""
        # Block Monday 2025-02-03 (= START + 4 weeks) with another patient
        eerste_kandidaat = self.START + timedelta(weeks=4)  # Monday 2025-02-03
        andere_patient = Patient.objects.create(
            naam='Piet Pietersen', geboortedatum=date(1985, 5, 15))
        Afspraak.objects.create(
            patient=andere_patient, arts=self.arts, datum=eerste_kandidaat)

        self._maak_recept()

        # Signal should skip Monday and pick Tuesday 2025-02-04
        afspraak = Afspraak.objects.get(recept__isnull=False)
        self.assertEqual(afspraak.datum, eerste_kandidaat + timedelta(days=1))


# ── Relaties: traversal, cascade, SET_NULL ────────────────────────────────
class RelatiesTests(BaseTestCase):
    MAANDAG = date(2025, 1, 6)  # Monday

    def _maak_recept(self):
        return Recept.objects.create(
            patient=self.patient, medicatie=self.medicatie, arts=self.arts,
            dosering='500mg', start_datum=self.MAANDAG, eind_datum=date(2025, 6, 30))

    # ── Many-to-many: Arts ↔ Patient ─────────────────────────────────────

    def test_arts_heeft_patient(self):
        """Arts.patienten bevat de toegevoegde patient."""
        self.arts.patienten.add(self.patient)
        self.assertIn(self.patient, self.arts.patienten.all())

    def test_patient_heeft_arts(self):
        """Patient is via related_name 'artsen' terug te vinden bij de arts."""
        self.arts.patienten.add(self.patient)
        self.assertIn(self.arts, self.patient.artsen.all())

    def test_arts_patient_verwijderen(self):
        """Na remove() is de patient niet meer gekoppeld aan de arts."""
        self.arts.patienten.add(self.patient)
        self.arts.patienten.remove(self.patient)
        self.assertNotIn(self.patient, self.arts.patienten.all())

    # ── related_name traversal (FK) ───────────────────────────────────────

    def test_arts_werkdagen(self):
        """arts.werkdagen geeft de juiste werkdagen terug."""
        self.assertEqual(self.arts.werkdagen.count(), 2)
        self.assertEqual(
            set(self.arts.werkdagen.values_list('dag_van_de_week', flat=True)),
            {0, 1})

    def test_patient_recepten(self):
        """Recept is via patient.recepten terug te vinden."""
        recept = self._maak_recept()
        self.assertIn(recept, self.patient.recepten.all())

    def test_arts_afspraken(self):
        """Afspraak is via arts.afspraken terug te vinden."""
        self._maak_recept()  # signal creates Afspraak linked to arts
        self.assertEqual(self.arts.afspraken.count(), 1)

    def test_recept_afspraken(self):
        """Afspraak is via recept.afspraken terug te vinden."""
        recept = self._maak_recept()  # signal creates Afspraak linked to recept
        self.assertEqual(recept.afspraken.count(), 1)

    # ── Cascade deletes ───────────────────────────────────────────────────

    def test_delete_patient_verwijdert_recepten(self):
        """Verwijderen van patient verwijdert ook alle bijbehorende recepten."""
        self._maak_recept()
        self.patient.delete()
        self.assertEqual(Recept.objects.count(), 0)

    def test_delete_patient_verwijdert_afspraken(self):
        """Verwijderen van patient verwijdert ook alle bijbehorende afspraken."""
        Afspraak.objects.create(
            patient=self.patient, arts=self.arts, datum=self.MAANDAG)
        self.patient.delete()
        self.assertEqual(Afspraak.objects.count(), 0)

    def test_delete_arts_verwijdert_werkdagen(self):
        """Verwijderen van arts verwijdert ook alle bijbehorende werkdagen."""
        self.assertEqual(Werkdag.objects.count(), 2)
        self.arts.delete()
        self.assertEqual(Werkdag.objects.count(), 0)

    def test_delete_arts_verwijdert_recepten(self):
        """Verwijderen van arts verwijdert ook alle bijbehorende recepten."""
        self._maak_recept()
        self.arts.delete()
        self.assertEqual(Recept.objects.count(), 0)

    def test_delete_medicatie_verwijdert_recepten(self):
        """Verwijderen van medicatie verwijdert ook alle bijbehorende recepten."""
        self._maak_recept()
        self.medicatie.delete()
        self.assertEqual(Recept.objects.count(), 0)

    # ── SET_NULL on Recept delete ─────────────────────────────────────────

    def test_delete_recept_zet_afspraak_recept_op_null(self):
        """Verwijderen van recept zet afspraak.recept op NULL (afspraak blijft bestaan)."""
        recept = self._maak_recept()  # signal creates Afspraak linked to recept
        afspraak = Afspraak.objects.get(recept=recept)
        recept.delete()
        afspraak.refresh_from_db()
        self.assertIsNone(afspraak.recept)
        self.assertEqual(Afspraak.objects.count(), 1)
