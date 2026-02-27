from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Medicatie(models.Model):
    naam = models.CharField(max_length=300, unique=True)
    omschrijving = models.TextField(blank=True)


class Patient(models.Model):
    naam = models.CharField(max_length=100)
    geboortedatum = models.DateField()


DAG_KEUZES = [
    (0, "Maandag"),
    (1, "Dinsdag"),
    (2, "Woensdag"),
    (3, "Donderdag"),
    (4, "Vrijdag"),
    (5, "Zaterdag"),
    (6, "Zondag"),
]


class Arts(models.Model):
    naam = models.CharField(max_length=100)
    patienten = models.ManyToManyField(Patient, blank=True, related_name="artsen")

    def werkdag_nummers(self):
        """Geeft een set van weekday-integers terug (0=ma, 6=zo)."""
        return set(self.werkdagen.values_list("dag_van_de_week", flat=True))


class Werkdag(models.Model):
    arts = models.ForeignKey(Arts, on_delete=models.CASCADE, related_name="werkdagen")
    dag_van_de_week = models.IntegerField(choices=DAG_KEUZES)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["arts", "dag_van_de_week"],
                name="unieke_werkdag_per_arts",
            )
        ]


class Recept(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="recepten")
    medicatie = models.ForeignKey(Medicatie, on_delete=models.CASCADE, related_name="recepten")
    arts = models.ForeignKey(Arts, on_delete=models.CASCADE, related_name="recepten")
    dosering = models.CharField(max_length=100)  # bv. "500mg 2x per dag"
    start_datum = models.DateField()
    eind_datum = models.DateField(null=True, blank=True)  # null = lopend recept

    def clean(self):
        if self.eind_datum and self.eind_datum < self.start_datum:
            raise ValidationError("Einddatum mag niet voor de startdatum liggen.")

        # Controleer op overlappende periodes voor dezelfde patient + medicatie
        overlappend = Recept.objects.filter(
            patient=self.patient,
            medicatie=self.medicatie,
        ).exclude(pk=self.pk)

        for recept in overlappend:
            bestaand_eind = recept.eind_datum
            nieuw_eind = self.eind_datum

            geen_overlap = (
                nieuw_eind is not None and nieuw_eind < recept.start_datum
            ) or (
                bestaand_eind is not None and bestaand_eind < self.start_datum
            )

            if not geen_overlap:
                raise ValidationError(
                    f"Overlappende periode voor {self.medicatie} bij patient {self.patient}."
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)



class Afspraak(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="afspraken")
    arts = models.ForeignKey(Arts, on_delete=models.CASCADE, related_name="afspraken")
    recept = models.ForeignKey(
        Recept, on_delete=models.SET_NULL, null=True, blank=True, related_name="afspraken"
    )
    datum = models.DateField()

    class Meta:
        constraints = [
            # Een arts kan maar 1 afspraak per dag hebben
            models.UniqueConstraint(
                fields=["arts", "datum"],
                name="een_afspraak_per_arts_per_dag",
            )
        ]

    def clean(self):
        # Afspraak moet op een werkdag van de arts vallen
        werkdagen = self.arts.werkdag_nummers()
        if self.datum.weekday() not in werkdagen:
            dag_naam = self.datum.strftime("%A")
            raise ValidationError(
                f"{self.arts} werkt niet op {dag_naam} ({self.datum})."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)



# ---------------------------------------------------------------------------
# Signal: plan automatisch een controleafspraak 4 weken na startdatum recept
# ---------------------------------------------------------------------------

@receiver(post_save, sender=Recept)
def plan_controleafspraak(sender, instance, created, **kwargs):  # noqa: ARG001
    if not created:
        return

    arts = instance.arts
    werkdagen = arts.werkdag_nummers()

    if not werkdagen:
        return  # Arts heeft geen werkdagen ingesteld, sla over

    # Zoek de eerste beschikbare werkdag op of na (startdatum + 4 weken)
    kandidaat = instance.start_datum + timedelta(weeks=4)

    for _ in range(365):  # maximaal 1 jaar zoeken
        if kandidaat.weekday() in werkdagen:
            bezet = Afspraak.objects.filter(arts=arts, datum=kandidaat).exists()
            if not bezet:
                Afspraak.objects.create(
                    patient=instance.patient,
                    arts=arts,
                    recept=instance,
                    datum=kandidaat,
                )
                return
        kandidaat += timedelta(days=1)
