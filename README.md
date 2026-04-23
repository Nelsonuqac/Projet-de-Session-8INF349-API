# Projet INF349

## Depot GitHub

Depot du projet :

- `https://github.com/Nelsonuqac/Projet-de-Session-8INF394-API.git`

## Vue d'ensemble

Ce projet implemente une API REST et une interface Web pour gerer un petit processus de commande :

- consultation des produits
- creation d'une commande avec un ou plusieurs produits
- ajout des informations client
- paiement asynchrone en arriere-plan avec RQ
- mise en cache Redis des commandes payees

## Technologies utilisees

- Python 3.6+
- Flask
- Peewee
- PostgreSQL
- Redis
- RQ
- Docker et Docker Compose

## Fichiers importants

- `api8inf349.py` : point d'entree Flask
- `inf349.py` : logique principale de l'application
- `models.py` : modeles Peewee
- `docker-compose.yml` : services PostgreSQL et Redis
- `Dockerfile` : image Docker de l'application
- `requirements.txt` : dependances Python
- `CODES-PERMANENTS` : codes permanents

## Variables d'environnement

L'application utilise les variables suivantes :

- `FLASK_APP=api8inf349`
- `FLASK_DEBUG=True`
- `REDIS_URL=redis://localhost`
- `DB_HOST=localhost`
- `DB_USER=user`
- `DB_PASSWORD=pass`
- `DB_PORT=5432`
- `DB_NAME=api8inf349`

Exemple passant le PowerShell :

```powershell
$env:FLASK_APP = "api8inf349"
$env:FLASK_DEBUG = "True"
$env:REDIS_URL = "redis://localhost"
$env:DB_HOST = "localhost"
$env:DB_USER = "user"
$env:DB_PASSWORD = "pass"
$env:DB_PORT = "5432"
$env:DB_NAME = "api8inf349"
```

## Installation locale

Depuis la racine du projet :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Lancer les dependances

###  Docker Compose

Le fichier `docker-compose.yml` lance :

- PostgreSQL 12 sur le port `5432`
- Redis 5 sur le port `6379`

PostgreSQL utilise un volume nomme `postgres_data` pour persister les donnees.
Redis n'utilise pas de volume.

Lancement :

```powershell
docker compose up -d
```

### Sans Docker

Si Docker n'est pas disponible, il faut avoir :

- un serveur PostgreSQL accessible avec les variables `DB_*`
- un serveur Redis accessible via `REDIS_URL`

## Initialiser la base de donnees

cette deuxieme remise 2 ne demande pas de creer la base PostgreSQL elle-meme.
L'application cree uniquement les tables avec :

```powershell
flask init-db
```

## Lancer l'application complete

Il faut utiliser deux terminaux.

### Terminal 1 : application Flask

```powershell
.\.venv\Scripts\Activate.ps1
$env:FLASK_APP = "api8inf349"
$env:FLASK_DEBUG = "True"
$env:REDIS_URL = "redis://localhost"
$env:DB_HOST = "localhost"
$env:DB_USER = "user"
$env:DB_PASSWORD = "pass"
$env:DB_PORT = "5432"
$env:DB_NAME = "api8inf349"
flask run
```

Par defaut, le serveur demarre sur `http://127.0.0.1:5000`.

### Terminal 2 : worker RQ

```powershell
.\.venv\Scripts\Activate.ps1
$env:FLASK_APP = "api8inf349"
$env:FLASK_DEBUG = "True"
$env:REDIS_URL = "redis://localhost"
$env:DB_HOST = "localhost"
$env:DB_USER = "user"
$env:DB_PASSWORD = "pass"
$env:DB_PORT = "5432"
$env:DB_NAME = "api8inf349"
flask worker
```

Le worker doit rester ouvert pendant les tests de paiement.

### Compatibilite Windows (RQ)

Sous Windows, `rq.Worker` standard ne peut pas utiliser `os.fork()` ni `SIGALRM`.
Le projet utilise donc automatiquement un worker compatible Windows via la commande `flask worker`.

Correctifs appliques dans le code :

- usage d'un worker non-fork sous Windows
- timeout base sur `TimerDeathPenalty` (au lieu de `SIGALRM`)
- client Redis configure sans `decode_responses` pour eviter les erreurs Unicode dans RQ

Si le worker fonctionne bien, vous devriez voir des logs du type :

- `default: inf349.process_payment_job(...)`
- `default: Job OK (...)`

## Interface Web

Une interface HTML minimale est disponible pour couvrir les principaux cas d'utilisation :

- `GET /ui` pour consulter les produits et creer une commande
- `GET /ui/order/<id>` pour afficher une commande, ajouter les informations client et lancer le paiement

Les pages utilisent Jinja2 pour le rendu HTML et JavaScript pour appeler les routes JSON existantes.

## API disponible

### Liste des produits

```http
GET /
```

### Creation de commande

L'API supporte les deux formats suivants.

Un seul produit :

```json
{ "product": { "id": 1, "quantity": 2 } }
```

Plusieurs produits :

```json
{
  "products": [
    { "id": 1, "quantity": 2 },
    { "id": 5, "quantity": 1 }
  ]
}
```

La reponse retourne `302` avec un header `Location: /order/<id>`.

### Consultation d'une commande

```http
GET /order/<id>
```

Retour possible :

- `200` avec le JSON de la commande
- `202` si le paiement est en cours
- `404` si la commande n'existe pas

### Mise a jour des informations client

```json
{
  "order": {
    "email": "test@test.com",
    "shipping_information": {
      "country": "Canada",
      "address": "201, rue President-Kennedy",
      "postal_code": "G7X 3Y7",
      "city": "Chicoutimi",
      "province": "QC"
    }
  }
}
```

Cette requete est envoyee vers :

```http
PUT /order/<id>
```

### Demarrer un paiement

```json
{
  "credit_card": {
    "name": "John Doe",
    "number": "4242424242424242",
    "expiration_year": 2030,
    "expiration_month": 12,
    "cvv": "123"
  }
}
```

Cette requete est envoyee vers :

```http
PUT /order/<id>
```

Retour possible :

- `202` si le paiement est parti en arriere-plan
- `409` si la commande est deja en cours de paiement
- `422` pour les erreurs de validation client
- `200` plus tard sur `GET /order/<id>` quand le worker a termine

## Cache Redis

Une commande payee est conservee dans PostgreSQL et mise en cache dans Redis.
Lors de `GET /order/<id>`, l'application verifie d'abord Redis et retourne la commande cachee si elle existe.
Une commande payee peut donc encore etre lue meme si PostgreSQL est indisponible, tant que sa version cachee est presente dans Redis.

## Paiement asynchrone avec RQ

Le paiement est execute en arriere-plan via RQ.

Comportement :

- `PUT /order/<id>` avec `credit_card` retourne `202` sans corps pendant le traitement
- `GET /order/<id>` retourne `202` sans corps tant que le paiement est en cours
- toute tentative de modification pendant le paiement retourne `409`
- une fois le worker termine, `GET /order/<id>` retourne `200` avec la commande mise a jour
- si le service distant refuse le paiement, l'erreur est persistee dans `transaction` et `GET /order/<id>` retourne quand meme `200`

## Docker

### Construire l'image

```powershell
docker build -t api8inf349 .
```

### Lancer le conteneur applicatif

```powershell
docker run -p 5000:5000 -e REDIS_URL=redis://localhost -e DB_HOST=localhost -e DB_USER=user -e DB_PASSWORD=pass -e DB_PORT=5432 -e DB_NAME=api8inf349 api8inf349
```

Si PostgreSQL et Redis roulent dans d'autres conteneurs, remplace `localhost` par `host.docker.internal`.

Cette image ne contient que l'application et ses dependances Python.
PostgreSQL et Redis doivent etre fournis separement.

## Verification rapide

Scenario minimal recommande :

1. lancer PostgreSQL et Redis
2. executer `flask init-db`
3. lancer `flask run`
4. lancer `flask worker`
5. ouvrir `http://127.0.0.1:5000/ui`
6. creer une commande
7. ouvrir la commande creee
8. ajouter les informations client
9. lancer le paiement
10. verifier que la commande devient payee

## Notes

- `favicon.ico` peut retourner `404`, ce n'est pas bloquant
- en PowerShell, preferer `curl.exe` plutot que `curl` pour tester l'API
