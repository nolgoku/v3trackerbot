# Étape 1 : Base Python
FROM python:3.11-slim

# Étape 2 : Dossier de travail dans le container
WORKDIR /app

# Étape 3 : Installer les dépendances système nécessaires à la compilation
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libssl-dev \
    libffi-dev \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Étape 4 : Copier les fichiers requirements
COPY requirements.txt .

# Étape 5 : Installer les dépendances Python
RUN pip install --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt

# Étape 6 : Copier le reste du code
COPY . .

# Étape 7 : Commande de lancement
CMD ["python", "V2TrackerBot.py"]
