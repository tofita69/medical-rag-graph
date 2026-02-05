import os
from dotenv import load_dotenv
from llama_index.core import SimpleDirectoryReader

# Import du constructeur intelligent que nous avons réparé
from MedicalGraphBuilder import MedicalGraphBuilder

load_dotenv()

class MedicalGraphIngestor:
    def __init__(self):
        # On initialise le "cerveau" (Builder) une seule fois
        print("🔗 Ingestor : Connexion au Builder...")
        self.builder = MedicalGraphBuilder()

    def process_pdf(self, pdf_path):
        print(f"📄 Ingestor : Lecture du fichier {pdf_path}...")
        
        # 1. Vérification basique
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"Fichier introuvable : {pdf_path}")

        # 2. Chargement du PDF via LlamaIndex
        reader = SimpleDirectoryReader(input_files=[pdf_path])
        documents = reader.load_data()
        
        # 3. Métadonnées (Pour savoir que ça vient d'un upload utilisateur)
        filename = os.path.basename(pdf_path)
        for doc in documents:
            doc.metadata = {
                "source": "PDF_Upload", 
                "filename": filename
            }

        # 4. Envoi au Builder pour extraction DeepSeek + Insertion Neo4j
        # C'est ici que le travail se fait (y compris le nettoyage des couleurs)
        self.builder.build_graph(documents)
        
        print(f"✅ Ingestor : Terminé. Le patient du fichier '{filename}' est dans le graphe.")
        return True

# Petit bloc de test si tu veux lancer ce fichier tout seul
if __name__ == "__main__":
    # Test manuel
    try:
        ingestor = MedicalGraphIngestor()
        # ingestor.process_pdf("ton_fichier_test.pdf")
        print("Ingestor initialisé avec succès.")
    except Exception as e:
        print(f"Erreur : {e}")