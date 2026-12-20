"""Guide d'utilisation intégré (bouton « Aide » ou touche F1)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QTextBrowser, QVBoxLayout, QWidget

from app.views.ui_helpers import make_button

SECTIONS: tuple[tuple[str, str], ...] = (
    ("Bien démarrer", """
<h2>Bien démarrer</h2>
<p>Au premier lancement, l'administrateur suit la carte <b>« Mise en route »</b> du tableau de bord :</p>
<ol>
<li><b>Paramètres</b> : nom, adresse, téléphone et logo de l'établissement (ils figurent sur les reçus et les bulletins).</li>
<li><b>Classes &amp; années</b> : vérifier l'année scolaire active et créer les classes.</li>
<li><b>Frais de scolarité</b> : indiquer le prix annuel de chaque classe.</li>
<li><b>Enseignants</b> : une fiche par enseignant, avec sa classe (un seul enseignant par classe).</li>
<li><b>Matières &amp; coefficients</b> : pour chaque classe, « Ajouter toutes les matières », puis les coefficients.</li>
<li><b>Élèves</b> : les ajouter un par un ou les importer depuis Excel (menu Import / Export).</li>
<li><b>Utilisateurs</b> : créer un compte pour chaque membre du personnel (un enseignant est relié à sa fiche).</li>
</ol>
<p>Astuce : la <b>recherche globale</b> (en haut, ou <b>Ctrl+K</b>) retrouve un élève, une classe, un enseignant,
un reçu ou un livre.</p>"""),
    ("Inscrire un élève", """
<h2>Inscrire un élève</h2>
<ol>
<li>Menu <b>Élèves</b> → <b>Nouvel élève</b>. Le matricule est proposé automatiquement.</li>
<li>Renseignez l'identité, le parent ou tuteur et, si vous le souhaitez, la photo.</li>
<li>Choisissez la classe dans le cadre « Inscription » pour l'inscrire tout de suite.</li>
</ol>
<p>Si un élève semblable existe déjà (même nom et même date de naissance), l'application vous le signale
avant d'enregistrer : vérifiez qu'il ne s'agit pas d'un doublon.</p>
<p>D'une année à l'autre, l'élève n'est <b>jamais recréé</b> : on le réinscrit (menu Inscriptions →
réinscription groupée).</p>"""),
    ("Encaisser un paiement", """
<h2>Encaisser un paiement</h2>
<ol>
<li>Menu <b>Paiements</b> → <b>Nouveau paiement</b> (ou <b>Ctrl+P</b> depuis n'importe quel écran).</li>
<li>Recherchez l'élève : le montant dû, déjà payé et restant s'affichent.</li>
<li>Saisissez le montant (il ne peut pas dépasser le reste), le mode de paiement et le payeur.</li>
<li>Faites signer le payeur et l'agent dans les cadres, puis validez.</li>
</ol>
<p>Le reçu <b>REC-année-numéro</b> est créé aussitôt : vous pouvez l'imprimer, l'enregistrer en PDF ou
l'ouvrir. Un paiement erroné n'est jamais supprimé : l'administrateur l'annule avec un motif.</p>"""),
    ("Faire l'appel", """
<h2>Faire l'appel (absences et retards)</h2>
<ol>
<li>Menu <b>Absences &amp; retards</b> → onglet <b>Appel de la classe</b>.</li>
<li>Choisissez la classe et la date, cochez les absents et indiquez les minutes de retard.</li>
<li>Cliquez sur <b>Enregistrer l'appel</b>.</li>
</ol>
<p>Pour justifier une absence (certificat, mot des parents) : onglet <b>Historique &amp; statistiques</b>,
sélectionnez la ligne puis <b>Justifier</b>. Le bouton <b>Exporter le rapport</b> produit un fichier Excel ou PDF.</p>"""),
    ("Saisir les notes", """
<h2>Saisir les notes</h2>
<ol>
<li>Menu <b>Notes &amp; bulletins</b> → onglet <b>Saisie des notes</b>.</li>
<li>Choisissez la classe, le trimestre et la matière, puis <b>Nouvelle évaluation</b>.</li>
<li>Indiquez le type (interrogation, devoir, composition), l'intitulé et le barème (sur 10 par défaut ; sur 20, sur 40… possibles),
puis tapez les notes. Laissez la case vide pour un élève absent.</li>
</ol>
<p>Les moyennes se calculent seules : moyenne de la matière = moyenne des notes ramenées sur 10 ;
moyenne générale = somme (moyenne × coefficient) ÷ somme des coefficients.</p>
<p>Un enseignant ne voit que sa classe, avec toutes les matières.</p>"""),
    ("Éditer les bulletins", """
<h2>Éditer les bulletins</h2>
<ol>
<li>Onglet <b>Résultats &amp; bulletins</b> : choisissez la classe et le trimestre. Le classement s'affiche.</li>
<li><b>Appréciation &amp; décision</b> : saisissez l'avis du conseil de classe pour un élève.</li>
<li><b>Bulletins de la classe</b> : un seul PDF contient tous les bulletins, prêt à imprimer.
Chaque bulletin est aussi archivé (dossier <i>exports/bulletins</i>) et visible depuis la fiche de l'élève.</li>
<li>Après le conseil, <b>Clôturer le trimestre</b> pour figer les notes.</li>
</ol>"""),
    ("Sauvegarder", """
<h2>Sauvegarder les données</h2>
<p>Toutes les données (élèves, paiements, notes, photos, signatures, logo…) sont dans <b>un seul fichier</b>.</p>
<ul>
<li>Menu <b>Sauvegardes &amp; journal</b> → <b>SAUVEGARDER LA BASE</b> : copie dans le dossier <i>backups</i>.</li>
<li><b>Sauvegarder vers un dossier…</b> : copie sur une <b>clé USB</b> ou un disque externe. À faire au moins
une fois par semaine ; le tableau de bord vous le rappelle.</li>
<li>En cas de problème : <b>Restaurer</b> une sauvegarde. Une copie de sécurité de la base actuelle est
faite automatiquement avant.</li>
</ul>"""),
    ("Qui peut faire quoi ?", """
<h2>Qui peut faire quoi ?</h2>
<table cellpadding="4">
<tr><td><b>Administrateur</b></td><td>tout, y compris utilisateurs, paramètres, annulations et sauvegardes.</td></tr>
<tr><td><b>Comptable</b></td><td>paiements, reçus, impayés, rapports financiers.</td></tr>
<tr><td><b>Directeur</b></td><td>tableau de bord, rapports, consultation, bulletins, journal.</td></tr>
<tr><td><b>Secrétaire</b></td><td>élèves, inscriptions, classes, enseignants, emplois du temps, absences,
bibliothèque, matériel.</td></tr>
<tr><td><b>Enseignant</b></td><td>notes, absences et emploi du temps de ses classes.</td></tr>
</table>
<p>Chacun ne voit dans le menu que ce qu'il a le droit de faire.</p>"""),
)


class HelpDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Aide — SYSGEST-SCOL")
        self.resize(900, 600)
        self.topics = QListWidget()
        self.topics.setFixedWidth(220)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(False)
        for title, _ in SECTIONS:
            self.topics.addItem(title)
        self.topics.currentRowChanged.connect(lambda row: self.text.setHtml(SECTIONS[row][1]))
        self.topics.setCurrentRow(0)
        body = QHBoxLayout()
        body.addWidget(self.topics)
        body.addWidget(self.text, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(make_button("Fermer", slot=self.accept), 0, Qt.AlignmentFlag.AlignRight)
