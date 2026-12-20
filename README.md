# SYSGEST-SCOL

**Système de gestion de la scolarité d'une école primaire.** Application de bureau Windows, 100 % hors ligne
(base SQLite locale), pour gérer les élèves, les inscriptions annuelles, les frais de scolarité, les
paiements avec **signatures du payeur et de l'agent**, les **reçus PDF numérotés**, les impayés, les
rapports, les imports/exports Excel, les utilisateurs, le journal d'audit et les sauvegardes.

---

## Sommaire

1. [Fonctionnalités](#fonctionnalités)
2. [Technologies](#technologies)
3. [Installation](#installation)
4. [Lancement](#lancement)
5. [Premier démarrage](#premier-démarrage-compte-administrateur-initial)
6. [Données de démonstration](#données-de-démonstration)
7. [Utilisation au quotidien](#utilisation-au-quotidien)
8. [Rôles et permissions](#rôles-et-permissions)
9. [Import Excel / CSV](#import-excel--csv)
10. [Exports](#exports)
11. [Sauvegarde et restauration](#sauvegarde-et-restauration)
12. [Exécutable Windows](#générer-lexécutable-windows)
13. [Tests](#tests)
14. [Structure du projet](#structure-du-projet)
15. [Base de données et règles métier](#base-de-données-et-règles-métier)
16. [Résolution des problèmes](#résolution-des-problèmes)

---

## Fonctionnalités

| Module | Contenu |
|---|---|
| **Connexion** | Mots de passe hachés (bcrypt), changement obligatoire à la première connexion, comptes désactivables |
| **Tableau de bord** | Élèves inscrits, payés, partiels, non payés, total encaissé, total restant ; graphiques (répartition, encaissements par mois, paiements par classe) — tout est calculé depuis la base |
| **Élèves** | Ajout, modification, photo d'identité, adresse du parent, **détection des doublons** (même nom et prénom, même inversés, et date de naissance compatible : confirmation demandée), désactivation/réactivation, suppression définitive des élèves sans historique (administrateur), recherche en temps réel, filtres par année et par classe, **export de la liste affichée** (Excel / CSV / PDF), matricule proposé automatiquement |
| **Fiche élève** | Photo, informations personnelles, inscription, situation financière (dû / payé / reste / statut), historique des paiements, reçus, **parcours scolaire** année par année avec les soldes, **historique des modifications** (journal d'audit de l'élève), **fiche PDF** à imprimer ou enregistrer (dans `exports/fiches_eleves/`) |
| **Inscriptions** | Inscription annuelle (un élève n'est jamais recréé d'une année à l'autre), refus des doubles inscriptions, capacité des classes, changement de classe/statut, **réinscription groupée** pour la rentrée |
| **Classes & années** | CP1, CP2, CE1, CE2, CM1, CM2 par défaut ; **ajout libre d'autres classes** (CP1 B, Grande section, 6ème…), niveau, section, capacité, enseignant ; bouton **Passer au primaire** pour une base créée avec les classes de lycée ; années scolaires (une seule active) |
| **Frais de scolarité** | Prix annuel de chaque classe par année, même prix pour toutes les classes sans prix (ou pour tout un niveau) en un clic, copie depuis une autre année, enregistrement groupé |
| **Paiements** | Recherche d'élève, solde en direct, contrôle « montant ≤ reste à payer », modes de paiement configurables, date, référence, **signatures à la souris / au stylet / tactile**, confirmation, annulation par l'administrateur avec motif obligatoire |
| **Reçus** | Numéro unique `REC-2026-000001`, PDF A4 (logo, en-tête de l'école, élève, montants, montant en lettres, signatures, agent), aperçu intégré, **Télécharger / Ouvrir / Imprimer** (impression Windows native), régénération |
| **Impayés** | Liste triée par reste, recherche, filtre classe, export Excel et PDF |
| **Rapports financiers** | Filtres année / classe / élève / période / statut / mode ; frais attendus, situation par élève, export CSV ; total encaissé, restant, nombre de payeurs et de paiements, répartitions par mode, classe et mois, liste des impayés ; export Excel et PDF |
| **Import / Export** | Import Excel/CSV avec validation, détection des doublons et prévisualisation ; exports élèves, paiements, impayés, historique en Excel / CSV / PDF |
| **Utilisateurs** | Création, modification du rôle, désactivation, réinitialisation du mot de passe ; protection du dernier administrateur |
| **Sauvegardes & journal** | Sauvegarde à chaud (dans `backups/` ou le dossier de son choix : clé USB…), date de la dernière sauvegarde et rappel après 7 jours, logo inclus dans la sauvegarde, restauration avec copie de sécurité automatique, journal d'audit filtrable (connexions, paiements, annulations, imports, exports…) |
| **Enseignants** | **Un seul enseignant par classe, pour toutes les matières** ; fiche (matricule, coordonnées, classe), historique, emploi du temps, désactivation, suppression contrôlée, export |
| **Matières & coefficients** | Matières ; attributions par classe et par année (enseignant, coefficient, heures/semaine) ; copie depuis l'année précédente |
| **Notes & bulletins** | Évaluations (interrogation, devoir, composition, sur 10 par défaut, autre barème possible), moyennes **sur 10** par matière, moyenne générale pondérée, rang (ex æquo), statistiques de classe, appréciations par matière et générales, décisions, clôture des trimestres, **bulletins PDF** archivés (`exports/bulletins/`), récapitulatif exportable ; un enseignant ne saisit que ses matières |
| **Emplois du temps** | Grille par classe ou par enseignant, contrôle des conflits (classe, enseignant, salle), volume horaire, export PDF / Excel / CSV |
| **Absences & retards** | Appel de classe, saisie individuelle, justification, filtres, statistiques (justifiées / non justifiées), rapport exportable, onglet dans la fiche élève |
| **Bibliothèque** | Livres, catégories, exemplaires, disponibilité, emprunts, retours, retards, historique, exports |
| **Matériel scolaire** | Inventaire (état, emplacement, responsable), entrées / sorties (stock jamais négatif), historique, exports |
| **Recherche globale** | Barre du haut ou **Ctrl+K** : élève, matricule, classe, enseignant, reçu, payeur, montant, livre (selon les droits) |
| **Apparence** | Mode clair / mode sombre, mémorisé pour chaque utilisateur (menu sous le nom de l'utilisateur, en haut à droite) |
| **Aide et mise en route** | Bouton **Aide** (ou **F1**) : guide pas à pas des tâches courantes ; carte **« Mise en route »** du tableau de bord (administrateur) : étapes de configuration restantes, chacune avec un bouton vers le bon écran |
| **Paramètres** | Nom, adresse, téléphone, e-mail et logo de l'école (en-tête des reçus), modes de paiement |

---

## Technologies

Python 3.12+, PySide6 (Qt 6 : widgets, Charts, PDF, impression), SQLAlchemy 2 + SQLite, ReportLab,
openpyxl, pandas, bcrypt, PyInstaller, pytest.

---

## Installation

Prérequis : **Python 3.12 ou plus récent** pour Windows ([python.org](https://www.python.org/downloads/)),
en cochant « Add python.exe to PATH ».

```powershell
cd "D:\Gestion de scolariter"
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Lancement

```powershell
.venv\Scripts\activate
python -m app.main
```

Raccourcis dans l'application : **F5** actualise la page, **Ctrl+P** ouvre un nouvel encaissement.

---

## Premier démarrage (compte administrateur initial)

Au premier lancement, la base `data\school.db` est **créée automatiquement**, avec :

* le compte **`admin` / `admin123`** ; le changement de mot de passe est demandé immédiatement ;
* les modes de paiement (Espèces, TMoney, Flooz, Chèque, Virement, Autre) ;
* les **années scolaires** à partir de **2025-2026** jusqu'à l'année suivant l'année en cours
  (l'année en cours est active). Chaque nouvelle année est ajoutée automatiquement à la rentrée ;
* les **classes du primaire** : **CP1, CP2, CE1, CE2, CM1 et CM2**
  (modifiables dans Classes & années ; créées seulement si aucune classe n'existe) ;
* les paramètres de l'établissement, à personnaliser.

**Mise en route conseillée (administrateur) :**

1. **Paramètres** : nom, adresse, téléphone et logo de l'école.
2. **Classes & années** : vérifier les années et les classes créées (ajouter ou désactiver si besoin).
3. **Frais de scolarité** : choisir l'année, saisir le prix de chaque classe (ou « Même prix pour
   toutes » → *Appliquer aux classes sans prix*), puis **ENREGISTRER LES FRAIS**. Obligatoire avant tout paiement.
4. **Enseignants** : créer la fiche de chacun et choisir sa classe. Dans **Matières & coefficients**, cliquer sur
   *Ajouter toutes les matières* pour chaque classe.
5. **Utilisateurs** : créer les comptes des caissiers et du directeur.
6. **Import / Export → Importer des élèves**, ou saisie dans **Élèves**.

---

## Données de démonstration

Les données fictives sont **totalement séparées** des données réelles (dossier `demo\`).

```powershell
python seed_demo.py            # crée demo\ (48 élèves, 6 classes du primaire, 3 années, ~50 paiements signés)
python seed_demo.py --reset    # recrée la démonstration
python -m app.main --demo      # lance l'application sur la démonstration
```

Comptes de démonstration : `admin / admin123`, `caisse / caisse123`, `directeur / directeur123`.

---

## Utilisation au quotidien

**Encaisser un paiement :** Élèves → recherche → double-clic (fiche) → *Enregistrer un paiement*
(ou menu Paiements → *Nouveau paiement*, ou **Ctrl+P**).

1. Vérifier le montant de la scolarité, le déjà payé et le reste.
2. Saisir le montant (le bouton *Solder* saisit le reste), le mode, le nom et le téléphone du payeur
   (préremplis avec le parent), la date et la référence.
3. Faire signer le payeur, puis l'agent.
4. Cliquer sur **VALIDER LE PAIEMENT** et confirmer.
5. L'aperçu du reçu s'ouvre : **Télécharger PDF**, **Ouvrir le PDF** ou **Imprimer**.

Le solde, l'historique, les impayés et le tableau de bord sont mis à jour immédiatement.
Les reçus sont enregistrés dans `receipts\REC-AAAA-NNNNNN.pdf`.

**Rentrée scolaire :** créer la nouvelle année (Classes & années), copier les frais (Frais de scolarité), la définir comme
active, puis utiliser **Inscriptions → Réinscription groupée** classe par classe.

---

## Rôles et permissions

| Fonction | Administrateur | Comptable | Directeur | Secrétaire | Enseignant |
|---|:-:|:-:|:-:|:-:|:-:|
| Élèves (consultation) | ✔ | ✔ | ✔ | ✔ | ✔ |
| Tableau de bord, reçus, impayés | ✔ | ✔ | ✔ | | |
| Exports | ✔ | ✔ | ✔ | ✔ | |
| Ajouter / modifier des élèves, inscriptions | ✔ | ✔ | | ✔ | |
| Enregistrer des paiements | ✔ | ✔ | | | |
| Annuler un paiement (motif obligatoire) | ✔ | | | | |
| Rapports | ✔ | ✔ | ✔ | | |
| Journal d'audit | ✔ | | ✔ | | |
| Classes, années, frais de scolarité | ✔ | | | ✔ | |
| Désactiver un élève, import | ✔ | | | | |
| Supprimer définitivement un élève sans historique | ✔ | | | | |
| Utilisateurs, sauvegardes, paramètres | ✔ | | | | |

« Comptable » est l'ancien rôle « Caissier » (même code `cashier` en base : les comptes existants le
conservent). Les droits des enseignants (notes, absences, emploi du temps) arriveront avec ces modules.

Chaque utilisateur choisit son apparence avec le bouton **Mode sombre / Mode clair** de la barre
supérieure ; le choix est enregistré dans son compte.

Les permissions sont vérifiées **dans la couche métier** (pas seulement dans l'interface).

---

## Import Excel / CSV

Menu **Import / Export → Importer des élèves**. Un modèle est téléchargeable depuis cet écran.

| Colonne | Obligatoire | Exemple |
|---|:-:|---|
| `matricule` | ✔ | ELV-2026-0001 |
| `nom` | ✔ | DOE |
| `prenom` | ✔ | Jean |
| `sexe` | | M / F / Masculin / Féminin |
| `date_naissance` | | 14/05/2018 (ou date Excel) |
| `lieu_naissance`, `telephone`, `adresse`, `parent`, `telephone_parent`, `adresse_parent` | | |
| `classe` | | CP2 (doit exister) |

Processus : **sélection → lecture → validation → détection des doublons → prévisualisation → import.**
L'écran affiche par exemple « 500 lignes trouvées : 480 nouvelles, 15 déjà existantes, 5 erreurs »,
avec le détail des erreurs ligne par ligne. Les élèves existants (même matricule) ne sont **jamais
modifiés**, et les lignes en erreur ne sont pas importées. Les **doublons probables** (même nom, prénom
et date de naissance qu'un élève existant ou qu'une autre ligne du fichier) sont listés à part et ne sont
importés que si l'on coche « Importer aussi les doublons probables ». L'import se fait en une seule transaction :
une erreur imprévue n'enregistre rien. Les séparateurs CSV `;`, `,` et tabulation sont reconnus,
ainsi que les encodages UTF-8 et Windows-1252.

## Exports

Dans **Import / Export → Exporter**, choisir l'année et le format (Excel, CSV ou PDF) :
`eleves_2026_2027`, `paiements_2026_2027`, `impayes_2026_2027`, `historique_2026_2027` (annulations
comprises). Les rapports s'exportent depuis l'écran **Rapports** en Excel (plusieurs onglets) ou en PDF.
Tous les fichiers sont placés dans `exports\`. Les CSV utilisent `;` et l'UTF-8 avec BOM, pour s'ouvrir
directement dans Excel en français.

---

## Sauvegarde et restauration

Menu **Sauvegardes & journal → Sauvegardes** (administrateur) :

* **SAUVEGARDER LA BASE** crée `backups\backup_AAAA-MM-JJ_HH-MM-SS.db`. La copie est cohérente même
  pendant l'utilisation (API de sauvegarde SQLite).
* **RESTAURER** (sélection dans la liste ou fichier) : confirmation, contrôle d'intégrité du fichier,
  **copie de sécurité automatique** de la base actuelle (`avant_restauration_…db`), restauration,
  puis reconnexion.

Recommandation : sauvegarder chaque jour et copier le dossier `backups\` sur un support externe.
Les signatures sont stockées dans la base : elles font donc partie des sauvegardes. Les PDF peuvent
être régénérés à tout moment.

---

## Générer l'exécutable Windows

```bat
build_exe.bat               :: dist\SYSGEST-SCOL\SYSGEST-SCOL.exe  (recommandé)
build_exe.bat --onefile     :: dist\SYSGEST-SCOL.exe  (fichier unique, démarrage plus lent)
build_exe.bat --skip-tests  :: sans relancer les tests
```

Le script installe les dépendances, lance les tests, génère l'icône et appelle PyInstaller
(`SYSGEST-SCOL.spec`). **Copiez tout le dossier `dist\SYSGEST-SCOL`** sur le poste de l'école.
Les dossiers `data\`, `receipts\`, `exports\`, `backups\` et `logs\` sont créés à côté de l'exécutable.
S'il est installé dans un dossier protégé (Program Files), ces dossiers sont créés dans
`%LOCALAPPDATA%\SYSGEST-SCOL`.

Le mode dossier est privilégié : il est plus fiable et plus rapide au démarrage que `--onefile`.

**Toujours générer avec `build_exe.bat`** (jamais `pyinstaller app/main.py`, qui produit un exécutable
incomplet). Après chaque génération, le script lance `SYSGEST-SCOL.exe --self-test`. Ce contrôle vérifie
les écrans, les modules, les ressources, la base et le PDF, et fait échouer le build s'il manque quelque chose.

### Envoyer l'application à un testeur

1. Lancer `build_exe.bat`.
2. Compresser le dossier `dist\SYSGEST-SCOL` en `.zip` et l'envoyer.
3. Le testeur décompresse le dossier où il veut (Bureau, Documents, clé USB…) et lance `SYSGEST-SCOL.exe`.

Au premier lancement, l'application crée automatiquement, **à côté de l'exécutable** :

```text
SYSGEST-SCOL/
├── SYSGEST-SCOL.exe
├── _internal/          (fichiers de l'application, ne pas modifier)
├── data/school.db      (base de données du testeur)
├── receipts/  exports/  backups/  logs/
```

Les données restent sur l'ordinateur du testeur. Pour lui envoyer une nouvelle version, il suffit de
remplacer `SYSGEST-SCOL.exe` et `_internal\` : ses dossiers `data\`, `receipts\`… sont conservés.
En cas de problème, demandez-lui le fichier `logs\sysgest.log`.

---

## Tests

```powershell
python -m pytest
```

169 tests : élèves (création, modification, recherche, matricule dupliqué), paiements
(unique, multiples, calcul du reste, paiement complet, dépassement, montants invalides, annulation),
reçus (numéro unique, PDF, données, signatures), import (valide, vide, doublons, colonnes manquantes,
données invalides), authentification (mot de passe, compte désactivé, permissions), exports,
rapports, sauvegarde/restauration, et **parcours d'interface complets** (Qt hors écran). Les tests
utilisent des bases temporaires : les données réelles ne sont jamais touchées.

---

## Structure du projet

```text
app/
  main.py                    Point d'entrée (boucle connexion → application → déconnexion)
  exceptions.py              Erreurs métier affichables
  config/                    constants.py, settings.py (chemins, mode démo), theme.py (style)
  database/                  database.py (moteur, sessions), init_db.py, migrations/
  models/                    Modèles SQLAlchemy (une table par fichier)
  services/                  Logique métier, indépendante de l'interface
    auth, user, school, tuition, student, enrollment, finance, payment, receipt,
    report, import, export, backup, settings, audit, permissions, container
    pdf/                     Reçu A4 et PDF tabulaires (ReportLab)
  views/                     Écrans PySide6 (une page par fichier) + impression
  widgets/                   Tableau triable, recherche, signature, graphiques, icônes, formulaire élève
  utils/                     Sécurité (bcrypt), validation, formatage, journalisation
  resources/icons/           Icône de l'application
data/  receipts/  exports/  backups/  logs/     Données (créées automatiquement)
demo/                        Données de démonstration (seed_demo.py)
tests/                       Tests pytest
seed_demo.py  run_sysgest.py  SYSGEST-SCOL.spec  build_exe.bat  tools/make_icon.py
```

Architecture en couches : **Interface → Services → Modèles ORM → SQLite**. Les écrans ne contiennent
aucune règle métier : ils appellent les services, qui valident, vérifient les permissions, journalisent
et gèrent les transactions (rollback automatique en cas d'erreur).

---

## Base de données et règles métier

Tables : `users`, `students`, `classes`, `school_years`, `enrollments`, `tuition_fees`, `payments`,
`payment_methods`, `receipts`, `receipt_sequences`, `audit_logs`, `app_settings`, et depuis la version 2 :
`teachers`, `teacher_subjects`, `subjects`, `class_subjects` (matière × classe × année, avec enseignant et
coefficient), `terms` (trimestres), `grades`, `subject_appreciations`, `report_cards`, `timetables`,
`attendance`, `library_categories`, `library_books`, `library_loans`, `equipment_categories`,
`school_equipment`, `equipment_movements`.

* **reste = montant de la scolarité − somme des paiements valides**. Les paiements annulés ne comptent pas.
* Statut : **NON PAYÉE** (rien payé), **PARTIELLE** (0 < payé < dû), **PAYÉE** (payé ≥ dû). Il est calculé,
  jamais stocké.
* Paiement strictement positif, toujours lié à une inscription, refusé s'il dépasse le reste, si aucun
  frais n'est défini, si la date est future ou si l'inscription n'est pas active.
* Un paiement n'est jamais supprimé : son annulation (motif obligatoire) est tracée et le reçu est marqué
  « ANNULÉ ».
* Un reçu par paiement, avec un numéro unique garanti par un compteur annuel et une contrainte UNIQUE.
  Chaque reçu reste figé à la situation de son propre paiement.
* Une inscription par élève et par année, et une seule année active (contraintes en base).
* Montants stockés en **entiers (FCFA)** : aucune erreur d'arrondi.
* Schéma versionné (`PRAGMA user_version`, version actuelle : 3) avec des migrations dans
  `app/database/migrations/`. Au démarrage, une base plus ancienne est **copiée dans `backups/`**
  (`avant_migration_v2_vers_v3_….db`) puis migrée en une seule transaction : en cas d'échec, rien n'est
  modifié. Une base créée par une version plus récente de l'application est refusée sans être touchée.

Variables d'environnement optionnelles : `SYSGEST_HOME` (dossier des données), `SYSGEST_DB_PATH`
(fichier SQLite), `SYSGEST_BCRYPT_ROUNDS` (coût bcrypt, 12 par défaut).

---

## Résolution des problèmes

| Problème | Solution |
|---|---|
| `ModuleNotFoundError: No module named 'app'` | Lancer depuis la racine du projet : `python -m app.main` |
| `ModuleNotFoundError: PySide6` | Activer l'environnement : `.venv\Scripts\activate` |
| Scripts bloqués dans PowerShell | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Mot de passe administrateur oublié | Restaurer une sauvegarde, ou demander à un autre administrateur de le réinitialiser (menu Utilisateurs) |
| « Impossible d'écrire … fermez le fichier » | Le fichier d'export est ouvert dans Excel : fermez-le et recommencez |
| « Aucun prix de scolarité n'est défini » | Menu **Frais de scolarité** : saisir le prix de la classe puis enregistrer |
| Le PDF du reçu est absent | Reçus → sélectionner le reçu → *Régénérer le PDF* |
| L'impression ne démarre pas | Vérifier l'imprimante par défaut de Windows, ou utiliser *Ouvrir le PDF* puis imprimer |
| « La base de données est en version N » | La base provient d'une version plus récente de l'application : mettre à jour SYSGEST-SCOL |
| Démarrage lent la première fois | Normal (chargement de Qt et de pandas) ; les démarrages suivants sont plus rapides |
| Toute autre erreur | Consulter `logs\sysgest.log` (le détail technique y est toujours enregistré) |
