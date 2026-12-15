# Nexus Overlay

Overlay de bureau **léger, moderne et 100 % portable** pour Windows 10/11.
Chaque widget (Performances, Média) vit dans sa **propre fenêtre déplaçable**,
toujours au premier plan. Une **barre façon Xbox Game Bar** (`Alt+G`) permet de
les activer, de les déplacer et d'ouvrir les paramètres. Les médias sont lus
directement depuis **VLC**, via SMTC Windows ou depuis le jeu Steam lancé.

> **Tout tient dans `main.py`.** Aucune installation, aucun service, aucune
> écriture dans le registre Windows. Les réglages sont enregistrés dans un
> `config.json` créé à côté du script ou de l'exécutable.

---

## Sommaire

- [Aperçu](#aperçu)
- [Fonctionnalités](#fonctionnalités)
- [Installation](#installation)
- [Lancement](#lancement)
- [Utilisation](#utilisation)
- [Raccourcis globaux](#raccourcis-globaux)
- [Configuration portable](#configuration-portable)
- [Widget Performances](#widget-performances)
- [Widget Multimédia & Steam](#widget-multimédia--steam)
- [Activer SMTC dans VLC](#activer-smtc-dans-vlc)
- [Steam : détection et couvertures](#steam--détection-et-couvertures)
- [Compiler en .exe portable](#compiler-en-exe-portable)
- [Architecture et ajout d'un widget](#architecture-et-ajout-dun-widget)
- [Dépannage](#dépannage)
- [Limitations connues](#limitations-connues)
- [Vie privée](#vie-privée)
- [Licence](#licence)

---

## Aperçu

```
┌──────────────────────────────────────────────────┐
│ ◆ NEXUS   Performances   Média   🔒   ⚙   ⏻     │  ← barre (Alt+G)
└──────────────────────────────────────────────────┘

┌──────────────────────────────────┐
│ PERFORMANCES               LIVE  │
│ CPU                         12 % │
│ ▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░ │
│ RAM       68 % · 9,9 / 14,6 Go   │
│ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░ │
│ GPU             37 % · 0,8 Go    │
│ ▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░ │
└──────────────────────────────────┘

┌──────────────────────────────────┐
│ MÉDIA & STEAM                VLC │
│ [cover]  Titre du morceau        │
│          Artiste · VLC           │
│          ⏮   ▶   ⏭              │
│          🔊 ▬▬▬▬▬▬▬▬▬ 80 % 👁 ⌄ │
│          ┌ VOLUME PAR APPLICATION ┐
│          │ VLC        ▬▬▬▬▬  80 % │
│          │ Spotify    ▬▬▬▬▬  60 % │
│          └───────────────────────┘
└──────────────────────────────────┘
```

Thème sombre, coins arrondis, ombre douce, **opacité réglable widget par
widget sur le fond uniquement** (le texte reste toujours opaque), fenêtres sans
bordure Windows, déplaçables à la souris et verrouillables.

---

## Fonctionnalités

- **Deux fenêtres indépendantes** : Performances et Média se déplacent,
  s'activent et se règlent séparément.
- **Barre façon Xbox Game Bar** sur `Alt+G` : pastilles d'activation des
  widgets, verrouillage, paramètres et bouton quitter.
- **Clic-à-travers intelligent** : barre fermée, les clics traversent le fond
  des widgets (ils ne gênent plus les jeux ni le bureau), mais les **boutons
  média, le curseur de volume et la flèche des applications restent
  cliquables** ; barre ouverte, tout redevient interactif.
- **Toujours au premier plan** (`WindowStaysOnTopHint`).
- **Sans bordure**, coins arrondis, fond translucide.
- **Opacité par widget, sur le fond uniquement** : le texte reste net et
  opaque, quel que soit le réglage.
- **Déplacement** à la souris, widget par widget, avec verrouillage global.
- **Widgets modulaires** : `BaseWidget` + registre `@register_widget`.
- **Fenêtre de paramètres** : engrenage de la barre ou raccourci global.
- **Activation/désactivation individuelle** de chaque widget.
- **Raccourcis globaux configurables** (`Alt+G` par défaut).
- **Sauvegarde automatique** des positions, des opacités, du verrouillage,
  des widgets actifs et des raccourcis dans `config.json`.
- **Aucune écriture dans le registre Windows** ; seules des lectures
  ponctuelles sont faites pour Steam.
- **Icônes dessinées à la main** (engrenage, alimentation, lecture, volume,
  chevron, œil) : aucun emoji ni icône système.
- **VLC direct** : lecture du titre / artiste via l'interface web locale de
  VLC (port et mot de passe lus dans `vlcrc`), avec repli sur le titre de sa
  fenêtre (titres français et anglais gérés, chemins de fichier nettoyés).
  La fenêtre VLC peut être **masquée pendant la lecture** et restaurée
  automatiquement à la pause ou à l'arrêt.
- **Playlists VLC** : les boutons précédent / suivant naviguent dans la
  playlist chargée (`.m3u`, dossier, etc.), avec ou sans interface web, et
  même quand la fenêtre VLC est masquée.
- **Bouton œil** sur le widget Média : masque réellement (`SW_HIDE`, pas une
  réduction) la fenêtre de l'application qui émet du son, et la réaffiche au
  clic suivant (ou automatiquement à la fin de la session audio / à l'arrêt
  de l'overlay).
- **Volume par application** : curseur pour l'application active et flèche
  déroulante listant toutes les applications qui utilisent le son, avec un
  réglage individuel. Priorité automatique à VLC, puis aux lecteurs de
  musique.
- **Multimédia SMTC** : pochettes, titre, artiste, source, précédent /
  lecture-pause / suivant.
- **Steam** : détection automatique du jeu lancé, nom et jaquette locale ou
  récupérée depuis l'API publique Steam, sans boutons de contrôle.

---

## Installation

### Prérequis

- **Windows 10 version 1607 ou supérieure**, ou **Windows 11**.
- **Python 3.10 à 3.12 recommandé** (testé avec Python 3.12).
  - Pour Python 3.13+, utilisez plutôt les paquets `winrt-*` (voir plus bas).
- Connexion Internet **facultative** : uniquement pour récupérer une jaquette
  Steam absente du cache local.

### Dépendances

Dans un terminal, depuis le dossier du projet :

```bat
python -m venv .venv
.venv\Scripts\activate
pip install PyQt6 psutil pycaw comtypes keyboard winsdk
```

Commande `pip install` exacte, sur une seule ligne :

```bat
pip install PyQt6 psutil pycaw comtypes keyboard winsdk
```

Détail des paquets :

| Paquet | Rôle |
|---|---|
| `PyQt6` | Interface, transparence, images, layouts |
| `psutil` | CPU, RAM et processus |
| `pycaw` + `comtypes` | Volume par application (sessions audio Windows) |
| `keyboard` | Raccourcis clavier globaux |
| `winsdk` | API Windows SMTC (`winrt` est aussi supporté) |

**GPU** : aucun paquet supplémentaire n'est nécessaire. L'utilisation est lue
via les compteurs de performance Windows (`GPU Engine` / `GPU Adapter
Memory`), qui fonctionnent pour **AMD, NVIDIA et Intel**. `GPUtil` et
`pyamdgpuinfo` restent des replis optionnels si ces compteurs sont
indisponibles :

```bat
pip install GPUtil pyamdgpuinfo
```

**Alternative SMTC avec `winrt`** (notamment pour les versions récentes de
Python) :

```bat
pip install winrt-runtime winrt-Windows.Media.Control winrt-Windows.Storage.Streams
```

`main.py` essaie d'abord `winsdk`, puis `winrt`. Il n'est pas nécessaire
d'installer les deux.

---

## Lancement

Toujours depuis le dossier du projet, avec l'environnement virtuel activé :

```bat
python main.py
```

Au premier lancement, `config.json` est créé automatiquement dans le même
dossier que `main.py`.

Pour lancer sans console (pratique en usage quotidien) :

```bat
pythonw main.py
```

### Double-clic sur `main.py`

Le double-clic utilise le Python associé aux fichiers `.py` de Windows, qui
n'est pas forcément celui de votre `.venv`. Si la console s'ouvre puis se
referme aussitôt, c'est presque toujours une dépendance manquante dans
**ce** Python-là. Installez-les avec :

```bat
python -m pip install PyQt6 psutil GPUtil keyboard winsdk
```

Comportement au double-clic :

- l'application se **relance automatiquement avec `pythonw`** : aucune
  console ne reste ouverte, et fermer une éventuelle fenêtre de commande
  n'arrête plus les widgets ;
- si une dépendance manque, une **boîte de dialogue** l'indique clairement au
  lieu de laisser une console se fermer trop vite ;
- si l'overlay tourne déjà, un nouveau double-clic **réaffiche l'instance
  existante** au lieu de bloquer sur « déjà en cours d'exécution ».

> Le message `qt.gui.icc: fromIccProfile: Failed to parse description` est un
> simple avertissement Qt lié au profil colorimétrique de l'écran. Il est sans
> gravité et désormais filtré par l'application.

> Si l'overlay reste invisible alors qu'il tourne, c'est souvent qu'un jeu est
> en **plein écran exclusif** : passez-le en plein écran sans bordure
> (*borderless*). Windows n'autorise alors plus aucun overlay au-dessus.

---

## Utilisation

| Élément | Action |
|---|---|
| **Barre** (`Alt+G`) | Afficher / masquer la barre façon Xbox Game Bar |
| Pastille **Performances** | Activer / désactiver le widget Performances |
| Pastille **Média** | Activer / désactiver le widget Média |
| Cadenas de la barre | Verrouiller / déverrouiller le déplacement des widgets |
| Engrenage dessiné | Ouvrir la fenêtre de paramètres |
| Bouton d'alimentation | Quitter Nexus Overlay |
| Glisser un widget | Le déplacer indépendamment (barre ouverte) |
| `Échap` | Fermer la barre ou les paramètres |

### Clic-à-travers

- **Barre fermée** : les clics passent à travers le fond des widgets. Ils
  restent visibles mais ne bloquent plus les clics du jeu ou du bureau.
- **Exceptions cliquables** : les boutons média, le curseur de volume, le
  bouton œil, la flèche d'expansion et les curseurs par application **restent
  actifs même barre fermée**. Vous pouvez donc piloter VLC, masquer la
  fenêtre de l'application audio ou régler le son sans rouvrir la barre.
- **Barre ouverte** (`Alt+G`) : tout redevient interactif, y compris le
  déplacement des widgets.
- Le passage à travers est calculé par `WM_NCHITTEST` : seuls les contrôles
  réels renvoient `HTCLIENT`, le reste renvoie `HTTRANSPARENT`. Aucun
  clignotement, aucune reconstruction des fenêtres, et plus de
  `WS_EX_TRANSPARENT` global qui bloquait les boutons.

### Comportement des widgets

Un widget désactivé est immédiatement masqué et ses workers sont arrêtés
(mise à jour CPU/RAM/GPU, SMTC, VLC, Steam). Il redémarre proprement lorsqu'il
est réactivé. Sa position et son opacité sont conservées.

La fenêtre de paramètres est séparée : sa hauteur s'adapte à l'écran et elle
défile si nécessaire. `Échap` la ferme.

---

## Raccourcis globaux

| Raccourci par défaut | Action |
|---|---|
| `Alt+G` | Afficher / masquer la barre des widgets |
| `Ctrl+Alt+G` | Ouvrir les paramètres |

`Alt+G` a été choisi pour éviter le conflit avec `Win+G` (Game Bar de Windows).

Les deux raccourcis sont **modifiables dans les paramètres** :

1. Ouvrir `⚙`.
2. Saisir une combinaison dans **Barre des widgets** ou **Paramètres**
   (exemples : `alt+g`, `ctrl+shift+g`, `ctrl+alt+m`).
3. Cliquer sur **Appliquer**.

La saisie est insensible à la casse et ignore les espaces. Les modificateurs
acceptés sont `ctrl`, `alt`, `shift` et `windows` (ou `win`). Il faut au moins
une touche autre qu'un modificateur. Les deux raccourcis doivent être
différents. Laisser les deux champs vides désactive les raccourcis globaux.

> **Attention** : si vous désactivez le raccourci de la barre et la fermez,
> les widgets restent visibles mais clic-à-travers, sans moyen d'ouvrir les
> paramètres. Dans ce cas, fermez l'application via le gestionnaire des tâches
> ou relancez-la après avoir supprimé `config.json`.

### Si un raccourci ne fonctionne pas

- Vérifiez que `keyboard` est installé : `pip show keyboard`.
- Fermez les applications qui utilisent déjà la même combinaison.
- Si l'application au premier plan est lancée **en administrateur**, Windows
  peut bloquer le hook d'une application non élevée : lancez alors
  l'overlay en administrateur.
- Certains jeux avec anti-triche bloquent les hooks clavier globaux ; utilisez
  une autre combinaison ou le bouton `⚙`.
- Le module `keyboard` peut être bloqué par un antivirus trop strict ;
  ajoutez une exception pour le dossier de l'application.

---

## Configuration portable

Le fichier est créé dans :

```
<dossier de main.py>\config.json
```

ou, pour un exécutable PyInstaller :

```
<dossier de l'exe>\config.json
```

Exemple :

```json
{
  "version": 2,
  "window": {
    "x": null,
    "y": null,
    "opacity": 0.94,
    "locked": false
  },
  "widgets": {
    "performance": {
      "enabled": true,
      "x": 885,
      "y": 24,
      "opacity": 0.94
    },
    "media": {
      "enabled": true,
      "x": 885,
      "y": 216,
      "opacity": 0.94
    }
  },
  "hotkeys": {
    "toggle": "alt+g",
    "settings": "ctrl+alt+g"
  },
  "vlc": {
    "hide_window": true
  }
}
```

| Clé | Signification |
|---|---|
| `widgets.<id>.enabled` | Widget actif ou non |
| `widgets.<id>.x`, `.y` | Position de la fenêtre ; `null` = position par défaut |
| `widgets.<id>.opacity` | Opacité du **fond** entre `0.15` et `1.0` |
| `window.locked` | `true` = déplacement verrouillé |
| `window.x`, `window.y`, `window.opacity` | Anciennes clés (v1), migrées automatiquement |
| `hotkeys.toggle` | Raccourci de la barre des widgets |
| `hotkeys.settings` | Raccourci des paramètres |
| `vlc.hide_window` | Masquer la fenêtre VLC pendant la lecture |

La sauvegarde est automatique et différée de quelques centaines de
millisecondes pour éviter les écritures excessives pendant un déplacement.
Les fenêtres sont recentrées automatiquement si elles sortent de l'écran
(écran débranché, changement de résolution).

Les anciennes configurations `version: 1` sont migrées : `widgets.<id>`
booléen devient `{enabled, x, y, opacity}`, et la position globale
`window.x/y` est reprise par le widget Performances.

**Pour réinitialiser** : fermez l'application, supprimez `config.json`, puis
relancez-la.

### Portabilité

- Aucun installeur, aucune inscription au démarrage, aucun service.
- Aucune écriture dans `HKCU`, `HKLM` ni `%APPDATA%`.
- Le fichier de configuration est le seul fichier écrit par l'application.
- Le registre Steam est uniquement **lu** (`RunningAppID`, `SteamPath`).
- Placez l'exécutable dans un dossier inscriptible (évitez
  `C:\Program Files`, qui nécessite des droits administrateur).

---

## Widget Performances

Mise à jour **chaque seconde** :

- **CPU** : pourcentage d'utilisation global.
- **RAM** : pourcentage utilisé et valeur `Go utilisés / Go totaux`.
- **GPU** : pourcentage d'utilisation, mémoire dédiée utilisée et température
  si le pilote l'expose.
  - Lecture générique via les compteurs Windows `GPU Engine` et
    `GPU Adapter Memory` (PDH) : **AMD, NVIDIA et Intel**.
  - L'utilisation correspond au moteur le plus chargé (3D, copie, vidéo…),
    comme dans le Gestionnaire des tâches.
  - Repli optionnel : `GPUtil` (NVIDIA) puis `pyamdgpuinfo` (AMD).
  - Si aucun compteur n'est disponible : `Indisponible` et barre grisée, sans
    erreur.

Le nom du GPU est disponible en tooltip sur la valeur. La lecture GPU passe
par un thread séparé : l'interface ne gèle jamais, même si le pilote met du
temps à répondre. La température n'est pas exposée par les compteurs
génériques ; elle apparaît seulement si `GPUtil`/`pyamdgpuinfo` la fournit.

---

## Widget Multimédia & Steam

Le widget choisit automatiquement son mode, dans cet ordre :

1. **VLC prioritaire** : si VLC joue un média, le widget affiche le titre,
   l'artiste et l'état lecture/pause, même si Steam est lancé.
2. **Steam** : sinon, si un jeu Steam est détecté, le widget affiche le jeu et
   sa jaquette, **sans boutons de contrôle**.
3. **SMTC** : sinon, si une session média Windows est active, le widget
   affiche la pochette, le titre, l'artiste, la source et les boutons
   précédent / lecture-pause / suivant.
4. **Aucun média** : un état vide propre est affiché.

### Mode VLC direct

VLC est lu **sans plugin** :

- **Interface web locale** : si elle est activée dans VLC, l'overlay interroge
  `http://127.0.0.1:<port>/requests/status.json` en lisant le port
  (`http-port`, 8080 par défaut) et le mot de passe (`http-password`) dans
  `%APPDATA%\vlc\vlcrc`. Il récupère le titre, l'artiste, l'album et l'état
  exact. C'est la source qui fait foi dès qu'elle répond ; l'overlay réessaie
  discrètement toutes les 4 secondes sinon, sans jamais bloquer l'interface.
- **Repli automatique** : sinon, l'overlay lit le titre de la fenêtre
  principale de VLC (`Artiste - Titre - Lecteur multimédia VLC`, `- VLC media
  player`, `- VLC`…). Les suffixes localisés sont retirés, les chemins de
  fichier sont réduits au nom du morceau sans dossier ni extension, et les
  marqueurs `(Paused)` / `(En pause)` sont reconnus. Les dialogues de VLC
  (« Erreurs », « Préférences ») sont ignorés.
- **Commandes** : les boutons précédent / lecture-pause / suivant utilisent
  l'interface web si elle est disponible (`pl_previous`, `pl_pause`,
  `pl_next`), sinon les raccourcis clavier par défaut de VLC (`P` précédent,
  `N` suivant, `Espace` lecture/pause) envoyés directement à la fenêtre VLC
  via `PostMessageW`. Cela fonctionne **même sans focus et fenêtre masquée**,
  contrairement aux touches multimédia globales.
- **Playlists** : une playlist chargée (`.m3u`, `.xspf`, dossier) défile donc
  normalement, y compris quand la fenêtre VLC est masquée. Les touches
  multimédia globales ne sont utilisées qu'en tout dernier recours.
- **Masquage de VLC** : quand VLC joue, **toutes** ses fenêtres principales
  visibles sont masquées (`SW_HIDE`) ; un garde-fou vérifie toutes les
  800 ms qu'aucune nouvelle fenêtre VLC n'est apparue pendant la lecture. Elles
  sont restaurées dès la pause, l'arrêt ou la fermeture de VLC. Ce
  comportement se règle dans **Paramètres → VLC**.
- **Bouton œil** : le bouton en forme d'œil, dans la barre de volume, masque
  la fenêtre de l'application qui émet réellement du son (VLC en priorité,
  sinon la session audio active la plus prioritaire). Le masquage utilise
  `ShowWindow(SW_HIDE)` : la fenêtre disparaît vraiment de l'écran et de la
  barre des tâches, ce n'est pas une simple réduction. Le clic suivant la
  réaffiche sans voler le focus (`SW_SHOWNOACTIVATE`). Pour VLC avec
  l'auto-masquage actif, le bouton collabore avec le garde-fou : réafficher VLC
  suspend l'auto-masquage jusqu'à la prochaine transition lecture/pause. Pour
  les autres applications, la fenêtre est aussi restaurée automatiquement si
  la session audio disparaît ou à l'arrêt de l'overlay. L'icône (œil ouvert /
  barré) et l'infobulle indiquent l'état et le nom de l'application ciblée.

Pour activer l'interface web (recommandé, donne aussi l'état lecture/pause) :

1. VLC → **Outils → Préférences**.
2. **Afficher les réglages** : **Tous**.
3. **Interface → Interfaces principales** : cochez **Web**.
4. **Interface → Lua → Lua HTTP** : laissez le mot de passe vide ou notez-le.
5. Redémarrez VLC.

Sans cette interface, le repli par titre fonctionne quand même, mais sans
pochette ni état de lecture/pause parfaitement fiable.

### Volume par application

Le widget Média intègre un vrai contrôle de volume Windows :

- **Curseur principal** : règle l'application audio prioritaire. Au démarrage,
  l'ordre de priorité est **VLC**, puis les lecteurs de musique (Spotify,
  Groove, TIDAL, Deezer, foobar2000, AIMP, Apple Music…), puis les autres
  applications actives.
- **Bouton haut-parleur** : coupe / rétablit le son de cette application.
- **Bouton œil** : masque / réaffiche la fenêtre de l'application qui émet du
  son (voir [Mode VLC direct](#mode-vlc-direct) pour VLC).
- **Flèche vers le bas** : apparaît dès qu'au moins deux applications utilisent
  le son. Elle déroule la liste complète, avec un curseur et un pourcentage
  par application.
- Le réglage est immédiat et se reflète aussi dans le mélangeur de volume
  Windows. Il utilise les sessions audio Windows via `pycaw` : aucune
  configuration supplémentaire.
- Les applications purement système (saisie de texte, coquille Windows,
  recherche) sont masquées de la liste.

Le widget s'agrandit automatiquement quand la liste est déployée, puis
reprend sa taille quand elle est refermée.

### Mode Multimédia (SMTC)

API native Windows `GlobalSystemMediaTransportControlsSessionManager` via
`winsdk` (ou `winrt`). Applications compatibles :

- Spotify ;
- Chrome, Edge, Firefox (lecteur média HTML5 avec Media Session) ;
- VLC (avec le plugin SMTC, voir ci-dessous) ;
- Groove / Media Player, foobar2000, TIDAL, Deezer, etc. ;
- la plupart des lecteurs qui exposent les contrôles média Windows.

Le bouton lecture/pause reflète l'état réel de la session. Les commandes sont
envoyées à l'application source via les méthodes SMTC natives
(`try_skip_previous_async`, `try_toggle_play_pause_async`,
`try_skip_next_async`). Windows ne fournit qu'une session « courante » : si
plusieurs lecteurs jouent en même temps, c'est celle choisie par Windows qui
est affichée.

La pochette est lue depuis le flux `thumbnail` de la session. Elle est mise
en cache tant que le morceau ne change pas.

---

## Activer SMTC dans VLC (optionnel)

> Nexus Overlay lit déjà VLC directement (interface web ou titre de fenêtre).
> Cette section n'est utile que si vous voulez que VLC apparaisse aussi dans
> les **contrôles média Windows** et dans le mode SMTC.

VLC 3.0.x n'expose pas toujours SMTC nativement. L'intégration se fait avec le
plugin open source **vlc-win10smtc** :

- Dépôt : <https://github.com/spmn/vlc-win10smtc>
- Téléchargements : <https://github.com/spmn/vlc-win10smtc/releases>

### Installation du plugin

1. Téléchargez l'archive correspondant à l'**architecture de votre VLC**
   (`x86` ou `x64`). L'architecture doit correspondre à `vlc.exe`, pas
   nécessairement à Windows.
2. Fermez VLC.
3. Copiez `libwin10smtc_plugin.dll` dans :

   ```
   <dossier VLC>\plugins\misc\
   ```

   Exemple : `C:\Program Files\VideoLAN\VLC\plugins\misc\`.
4. Redémarrez VLC.
5. Ouvrez **Outils → Préférences**.
6. En bas à gauche, réglez **Afficher les réglages** sur **Tous**.
7. Allez dans **Interface → Interfaces de contrôle**.
8. Cochez **Windows SMTC integration**.
9. Cliquez sur **Enregistrer**, puis redémarrez VLC.

### Vérification

1. Lancez un fichier audio ou vidéo dans VLC.
2. Ouvrez les contrôles média Windows (touche `Win+A` sur Windows 11, ou le
   panneau volume/média).
3. VLC doit apparaître comme source, avec titre et boutons.
4. L'overlay Nexus doit afficher la même session.

Le plugin nécessite :

- VLC 3.0.x ou VLC 4.0.0-dev ;
- Windows 10 version 1607+ ou Windows 11 ;
- le **Microsoft Visual C++ Redistributable 2015-2022** correspondant à
  l'architecture de VLC.

Si VLC n'apparaît toujours pas, vérifiez que le plugin est dans le bon dossier,
que VLC a bien été redémarré et que l'option est cochée. Les versions récentes
de VLC peuvent aussi intégrer SMTC nativement : dans ce cas, le plugin n'est
pas nécessaire.

---

## Steam : détection et couvertures

### Détection

- Lecture de `HKCU\Software\Valve\Steam\RunningAppID` (valeur DWORD).
- Si la valeur est absente ou nulle, un repli scanne les processus dont
  l'exécutable se trouve sous `steamapps\common` et retrouve l'AppID via les
  fichiers `appmanifest_<id>.acf`.
- Le registre n'est **jamais modifié**.

### Nom du jeu

Ordre de résolution :

1. `Steam\appcache\librarycache\<appid>.json` ;
2. `Steam\steamapps\appmanifest_<appid>.acf` (champ `name`) ;
3. API publique Steam Store (`appdetails`).

### Jaquette

Ordre de résolution :

1. cache local Steam :
   - `appcache\librarycache\<appid>_header.jpg` ;
   - `appcache\librarycache\<appid>_library_600x900.jpg` ;
   - `appcache\librarycache\<appid>\header.jpg` ;
   - `config\grid\<appid>.jpg` (covers personnalisées) ;
2. API publique Steam (`header_image`), si Internet est disponible.

Si aucune jaquette n'est trouvée, un placeholder sombre avec un `S` est
affiché. Le mode Steam masque volontairement les boutons précédent /
lecture-pause / suivant : ce n'est pas un lecteur média.

> Les jeux lancés hors de Steam, les émulateurs et les launchers tiers ne sont
> pas détectés de manière fiable. Le mode Steam est un complément, pas un
> gestionnaire de bibliothèque universel.

---

## Compiler en .exe portable

Installez PyInstaller dans l'environnement virtuel :

```bat
pip install pyinstaller
```

Commande demandée, à exécuter depuis le dossier du projet :

```bat
pyinstaller --onefile --noconsole main.py
```

Résultat :

```
dist\main.exe
```

L'exécutable est autonome : Python, PyQt6 et les dépendances sont embarqués.
Au lancement, `config.json` est créé **à côté de `main.exe`** (grâce à
`sys.executable`), et non dans le dossier temporaire d'extraction.

### Version nommée et icône

```bat
pyinstaller --onefile --noconsole --name NexusOverlay main.py
```

Avec une icône personnelle (facultatif) :

```bat
pyinstaller --onefile --noconsole --name NexusOverlay --icon icon.ico main.py
```

### Si SMTC n'est pas détecté dans l'exe

Les imports SMTC sont statiques dans `main.py`, ce qui permet normalement à
PyInstaller de les embarquer automatiquement. En cas de souci, forcez la
collecte :

```bat
pyinstaller --onefile --noconsole --name NexusOverlay --collect-all winsdk main.py
```

Ou, si vous utilisez les paquets `winrt` :

```bat
pyinstaller --onefile --noconsole --name NexusOverlay --collect-all winrt main.py
```

### Si le volume par application n'est pas détecté dans l'exe

`pycaw` s'appuie sur `comtypes` et des interfaces COM Windows. Forcez leur
collecte :

```bat
pyinstaller --onefile --noconsole --name NexusOverlay --collect-all pycaw --collect-all comtypes main.py
```

### Conseils de compilation

- Testez d'abord la version source (`python main.py`) : c'est plus facile à
  diagnostiquer.
- Pour voir les erreurs d'un exe, compilez temporairement sans
  `--noconsole` (donc avec une console).
- `--onefile` extrait les fichiers dans `%TEMP%\_MEI...` à chaque lancement :
  c'est normal. Le `config.json` reste à côté de l'exe.
- Windows Defender ou un antivirus peut signaler un exe PyInstaller ou un
  hook clavier global : ajoutez une exception si nécessaire.
- L'exe doit être placé dans un dossier inscriptible pour que `config.json`
  puisse être créé.
- GPUtil a besoin de `nvidia-smi` dans le `PATH` ; les pilotes NVIDIA
  l'installent généralement dans `C:\Windows\System32`.

---

## Architecture et ajout d'un widget

### Principe

Chaque widget hérite de `BaseWidget` et s'enregistre avec le décorateur
`@register_widget`. Le registre `WIDGET_CLASSES` est parcouru au démarrage pour
créer une `WidgetWindow` par widget, une pastille dans la `GameBar` et une
carte dans les paramètres. `NexusApp` orchestre le tout. Il n'y a rien d'autre
à modifier.

```python
class BaseWidget(QWidget):
    id = ""                 # clé dans config.json
    display_name = ""       # nom complet dans les paramètres
    bar_label = ""          # nom court dans la barre (ex. « Média »)
    description = ""        # sous-titre dans les paramètres
    default_enabled = True

    def start(self): ...    # démarre workers / timers
    def stop(self): ...     # arrête proprement
```

### Exemple : ajouter une horloge

Ajoutez ce code dans `main.py`, après `MediaWidget` et avant la section
`Fenêtres de widgets indépendantes` (l'ordre de déclaration détermine l'ordre
d'affichage et l'empilement par défaut) :

```python
@register_widget
class ClockWidget(BaseWidget):
    id = "clock"
    display_name = "Horloge"
    bar_label = "Horloge"
    description = "Heure locale, mise à jour chaque seconde"
    default_enabled = False

    def __init__(self, config, parent=None):
        super().__init__(config, parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.label = QLabel("--:--:--")
        self.label.setObjectName("MediaTitle")
        layout.addWidget(self.label)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

    def _tick(self):
        self.label.setText(time.strftime("%H:%M:%S"))

    def start(self):
        self._tick()
        self.timer.start()

    def stop(self):
        self.timer.stop()
```

Relancez l'application :

- le widget obtient sa propre fenêtre et sa pastille dans la barre ;
- il apparaît aussi dans la fenêtre de paramètres ;
- il est désactivé par défaut (`default_enabled = False`) ;
- sa clé `clock` est ajoutée automatiquement à `config.json` ;
- l'activer démarre son timer, le désactiver l'arrête.

### Règles à respecter

- `id` doit être unique et stable (il sert de clé de configuration).
- `bar_label` doit rester court (il tient dans une pastille de la barre).
- Toujours implémenter `stop()` pour les threads, timers et ressources.
- Ne pas bloquer le thread graphique : utiliser un `QThread` ou un thread
  Python + signaux Qt pour les opérations lentes (réseau, GPU, SMTC, VLC).
- Les widgets sont ajoutés automatiquement dans l'ordre de déclaration.
- Les paramètres et la barre se mettent à jour tout seuls à partir du
  registre.

---

## Dépannage

### Les widgets ne s'affichent pas

- Appuyez sur `Alt+G` : la barre et les widgets activés reviennent au premier
  plan.
- Si un message « déjà en cours d'exécution » apparaît, l'application tourne
  déjà : relancez `main.py` pour la réafficher, ou utilisez `Alt+G`.
- Sur un jeu en **plein écran exclusif**, les overlays classiques ne sont pas
  visibles : passez le jeu en **plein écran sans bordure** (borderless).
- Vérifiez que le dossier de l'application est accessible en écriture.
- En double-clic, vérifiez que les dépendances sont installées dans le Python
  associé aux `.py` (voir [Double-clic sur `main.py`](#double-clic-sur-mainpy)).

### Les widgets ne réagissent pas aux clics

- **Fond du widget** : c'est normal quand la barre est fermée, les clics
  passent à travers. Appuyez sur `Alt+G` pour rendre tout interactif.
- **Boutons média et curseurs** : ils restent cliquables même barre fermée.
  Si ce n'est pas le cas, vérifiez qu'une autre fenêtre « toujours au premier
  plan » ne les recouvre pas.
- Si aucun bouton ne répond, ouvrez la barre : elle désactive complètement le
  clic-à-travers.

### VLC n'apparaît pas dans le widget Média

- Vérifiez que VLC joue réellement (pas seulement ouvert).
- Activez l'interface web de VLC (section [Mode VLC direct](#mode-vlc-direct))
  pour un affichage fiable du titre et de l'état.
- Sans interface web, le repli lit le titre de la fenêtre VLC ; il faut donc
  que la fenêtre VLC ait un titre de média. Les suffixes `- Lecteur multimédia
  VLC`, `- VLC media player` et `- VLC` sont reconnus.
- Si la fenêtre VLC est masquée par l'overlay, le titre reste lu : ne fermez
  pas VLC.
- Le widget affiche VLC en priorité sur Steam et SMTC.

### Précédent / suivant ne changent pas de piste

- Sans interface web, l'overlay envoie les raccourcis clavier par défaut de
  VLC (`P`, `N`, `Espace`) à la fenêtre VLC, même masquée. Si vous avez
  modifié ces raccourcis dans VLC, activez l'interface web (section
  [Mode VLC direct](#mode-vlc-direct)) : elle utilise les commandes de
  playlist (`pl_previous`, `pl_next`, `pl_pause`).
- Vérifiez qu'une playlist est bien chargée et que VLC joue un média.
- En mode titre (sans interface web), l'état lecture/pause est déduit du titre
  de la fenêtre : après un clic sur pause, l'icône se met à jour de façon
  optimiste jusqu'à la piste suivante.

### Le bouton œil ne masque rien / la fenêtre reste visible

- Le bouton agit sur l'application qui **émet du son** : vérifiez qu'une
  session audio active correspond bien à l'application visée.
- Pour une application sans fenêtre principale visible (icône de zone de
  notification uniquement), il n'y a rien à masquer : l'infobulle l'indique.
- Pour VLC avec l'auto-masquage actif, le bouton réaffiche ou remasque VLC
  via l'overlay ; si VLC est relancé, le garde-fou le masque à nouveau.
- Une fenêtre réaffichée l'est sans voler le focus ; cliquez dessus ou
  utilisez `Alt+Tab` si besoin.

### Le GPU affiche « Indisponible »

- La lecture standard utilise les compteurs Windows `GPU Engine`. Vérifiez
  qu'ils existent :

  ```bat
  typeperf "\GPU Engine(*)\Utilization Percentage" -sc 1
  ```

- Si les compteurs sont absents ou corrompus, reconstruisez-les dans un
  terminal **administrateur** :

  ```bat
  lodctr /r
  ```

- Le nom du GPU est visible dans le tooltip de la valeur.
- La température n'est pas fournie par les compteurs génériques : c'est normal
  qu'elle n'apparaisse pas sur de nombreux GPU intégrés.
- Repli possible : `pip install GPUtil` (NVIDIA) ou `pip install pyamdgpuinfo`
  (AMD).

### Le volume n'apparaît pas / ne fonctionne pas

- Installez les dépendances audio :

  ```bat
  pip install pycaw comtypes
  ```

- La barre de volume n'apparaît que lorsqu'au moins une application utilise
  réellement le son. Lancez une lecture, puis attendez une seconde.
- La flèche vers le bas n'apparaît qu'à partir de **deux** applications audio.
- Si le curseur bouge mais que le son ne change pas, vérifiez que l'application
  n'utilise pas une sortie audio exclusive ou un périphérique différent.
- Le réglage agit sur la session Windows de l'application (mélangeur de
  volume), pas sur le volume interne propre à VLC.

### SMTC n'affiche aucun média

- Installez `winsdk` : `pip install winsdk`.
- Vérifiez que le média joue réellement et apparaît dans les contrôles média
  Windows.
- Pour VLC, installez et activez le plugin SMTC (section dédiée).
- Windows ne renvoie qu'une session courante : fermez les autres lecteurs ou
  mettez le lecteur souhaité au premier plan.
- Dans un exe PyInstaller, recompilez avec `--collect-all winsdk` si besoin.

### VLC n'apparaît pas dans SMTC

- Le plugin doit correspondre à l'architecture de VLC (x86/x64).
- Le DLL doit être dans `<VLC>\plugins\misc\`.
- L'option **Windows SMTC integration** doit être cochée dans les préférences
  avancées.
- Redémarrez VLC après chaque modification.
- Installez le Visual C++ Redistributable 2015-2022.

### La jaquette Steam est absente

- Steam n'a peut-être pas encore mis l'image en cache.
- L'API Steam peut être bloquée par le réseau ou le pare-feu.
- Vérifiez `Steam\appcache\librarycache\` et `Steam\config\grid\`.
- Le placeholder `S` est normal si aucune image n'est disponible.

### Le raccourci global ne réagit pas

Voir [Raccourcis globaux](#raccourcis-globaux). En résumé : installer
`keyboard`, éviter les conflits, lancer en administrateur si l'application
active est élevée, et vérifier l'antivirus.

### `config.json` n'est pas créé

Le dossier est probablement en lecture seule (par exemple
`C:\Program Files`). Déplacez `main.py` ou l'exe dans un dossier utilisateur
inscriptible.

### L'exe est bloqué ou supprimé par l'antivirus

Les exécutables PyInstaller et les hooks clavier globaux sont parfois
détectés à tort. Ajoutez une exception, ou signez l'exécutable. Vous pouvez
aussi distribuer la version source (`python main.py`) avec un environnement
Python portable.

### L'interface est trop grande / trop petite

Qt6 gère le scaling DPI Windows. Si nécessaire, ajustez le facteur de mise à
l'échelle de l'écran dans Windows, ou modifiez `WINDOW_WIDTH` et les tailles
de police dans `main.py`.

---

## Limitations connues

- Les jeux en plein écran exclusif peuvent masquer les widgets ; utilisez le
  mode fenêtré sans bordure.
- Le clic-à-travers du fond est désactivé tant que la barre est ouverte ; les
  contrôles média restent cliquables même barre fermée.
- Windows SMTC ne fournit qu'une session média « courante ».
- La température GPU n'est pas exposée par les compteurs Windows génériques ;
  elle n'apparaît que si `GPUtil`/`pyamdgpuinfo` la fournit.
- Le volume par application dépend des sessions audio Windows : une
  application en sortie exclusive (ASIO, WASAPI exclusive) peut ignorer le
  réglage.
- La liste de volume masque les sessions purement système ; une application
  sans session audio active n'apparaît pas.
- La détection Steam repose sur `RunningAppID` et un repli par processus ;
  les jeux non-Steam ne sont pas couverts.
- L'API Steam Store est facultative et peut être indisponible hors ligne.
- Le plugin VLC SMTC est un composant tiers ; sa compatibilité dépend de la
  version de VLC et de Windows. Il n'est pas nécessaire pour le mode VLC
  direct.
- Le repli VLC par titre de fenêtre ne fournit pas de pochette ni d'état
  lecture/pause parfaitement fiable : l'état lecture/pause est déduit du titre
  et, après un clic sur pause, conservé de façon optimiste jusqu'au prochain
  changement de piste. Activez l'interface web pour un état exact.
- Sans interface web, les commandes VLC supposent les raccourcis clavier par
  défaut (`P`, `N`, `Espace`). Si vous les avez personnalisés, utilisez
  l'interface web.
- Le masquage d'une application non-VLC agit sur ses fenêtres principales
  visibles ; les fenêtres créées après le clic ou les applications sans
  fenêtre visible ne sont pas masquées.
- L'opacité s'applique au fond de chaque widget ; le texte et les barres de
  progression restent opaques.

---

## Vie privée

- Aucune télémétrie, aucun compte, aucun serveur maison.
- Aucune écriture dans le registre Windows.
- Seule requête Internet : l'API publique Steam Store, uniquement lorsqu'un
  nom ou une jaquette manque localement.
- VLC est interrogé uniquement en **local** (`127.0.0.1:8080` par défaut, ou
  le port/mot de passe définis dans `%APPDATA%\vlc\vlcrc`), jamais via
  Internet. `vlcrc` est seulement lu, jamais modifié.
- Les données de configuration restent dans `config.json`, à côté de
  l'application.

---

## Licence

MIT. Vous pouvez utiliser, modifier et redistribuer ce projet librement.
Les marques Steam, VLC, Windows et les jaquettes appartiennent à leurs
propriétaires respectifs.
