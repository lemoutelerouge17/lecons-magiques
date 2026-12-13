# Leçons Magiques

**Transforme une leçon d'école en petit dessin animé raconté, adapté à l'âge de l'enfant.**

On photographie la leçon, on dépose son PDF, ou on tape simplement le sujet, et le PC prépare en quelques minutes un diaporama illustré, lu à voix haute par un conteur. Une appli Android permet d'envoyer les photos depuis le téléphone ou la tablette de la maison.

## Ce que ça fait

1. Lit la leçon (photos, PDF ou texte) et la réécrit avec des mots simples, en expliquant les mots difficiles (IA Gemini ou Claude).
2. Dessine une illustration par étape, **sur le PC** (Z-Image-Turbo, carte NVIDIA 12 Go et plus ; sinon dessins simplifiés).
3. Enregistre la voix du conteur phrase par phrase, **sur le PC** (Chatterbox Multilingual), et vérifie chaque phrase à l'écoute (Whisper).
4. Assemble un diaporama HTML qui défile au rythme de la voix et fonctionne hors ligne.

## Installation rapide (Windows 10/11, 64 bits)

1. Télécharger ce dépôt (**Code › Download ZIP**) et le décompresser, par exemple dans Documents.
2. Double-cliquer sur **`Installer.bat`** (20 min à 1 h selon la connexion ; 12 Go d'espace, 50 Go avec les illustrations).
3. Lancer **Leçons Magiques** depuis le raccourci du Bureau, puis coller une [clé Gemini gratuite](https://aistudio.google.com/apikey) dans l'onglet *Réglages*.

L'appli Android (Android 10 et plus) se trouve dans les **[Releases](../../releases)**, ou se télécharge depuis l'onglet *Appli mobile* du logiciel.

Le guide complet est dans **`Guide Lecons Magiques.pdf`**.

## Organisation du dépôt

| Dossier | Contenu |
| --- | --- |
| `app/` | Le logiciel (Python, FastAPI) et son interface web |
| `app/voix/` | Les voix fournies (voir `SOURCE.txt`) |
| `installeur/` | Script d'installation, dépendances, téléchargement des modèles |
| `android/` | Appli Android (APK dans les Releases) |

## Confidentialité

Tout se passe sur le PC, sauf l'écriture du texte : le sujet, la consigne et les photos sont envoyés à Google (ou Anthropic) pour rédiger l'explication. Les clés API et le code d'accès restent dans `donnees/`, qui n'est jamais publié.

La clé Gemini doit être créée par un adulte : les [conditions de l'API Gemini](https://ai.google.dev/gemini-api/terms) la réservent aux 18 ans et plus.

## Licences

- Leçons Magiques : [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/deed.fr), partage et modification libres, **usage commercial interdit** (voir `LICENSE`).
- Chatterbox Multilingual (Resemble AI) : MIT, avec filigrane audio invisible.
- Z-Image-Turbo (Tongyi-MAI) : Apache 2.0. Whisper / faster-whisper : MIT.
- Voix « Jean » : Jean Lambert pour LibriVox, domaine public.
- Voix « Le conteur » : enregistrée par l'auteur, fournie avec son accord.

## Participer

Les retours sont les bienvenus ! Voir [`CONTRIBUTING.md`](CONTRIBUTING.md) : signaler un bug, proposer une idée, améliorer une explication ou une traduction.
