import os
import json
import re
from dotenv import load_dotenv
from neo4j import GraphDatabase
from llama_index.llms.openai_like import OpenAILike
from datasets import load_dataset
import uuid
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

# Base de données Vectorielle (Qdrant)
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance, PointStruct

load_dotenv()

class HuggingFaceIngestor:
    def __init__(self):
        print("🔧 Initialisation Ingestor ReXGradient (Clean Arch)...")
        self.uri = os.getenv("NEO4J_URI")
        self.user = os.getenv("NEO4J_USERNAME")
        self.password = os.getenv("NEO4J_PASSWORD")
        self.db_name = "clinical"
        self.driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
        # AVANT (Mode Dossier Local - Invisible dans le Dashboard) :
        self.qdrant = QdrantClient(path="MICRO_PROJET_/Data/qdrant_rex_db")
        # Assurez-vous que votre Docker Qdrant tourne sur le port 6333
        self.qdrant = QdrantClient(url="http://localhost:6333")
        self.collection_name = "rex_clinical_notes"
        self.embed_model = HuggingFaceEmbedding(model_name="intfloat/multilingual-e5-small")

        # Création automatique de la collection si elle n'existe pas
        if not self.qdrant.collection_exists(self.collection_name):
            self.qdrant.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=384, distance=Distance.COSINE)
            )
            print("✅ Collection Qdrant 'rex_clinical_notes' vérifiée/créée.")
            
        self.llm = OpenAILike(
            model="deepseek-chat",
            api_base="https://api.deepseek.com",
            api_key=os.getenv("DEEPSEEK_API_KEY"),
            is_chat_model=True,
            temperature=0.0
        )

    def extract_json(self, text):
        try:
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match: return json.loads(match.group())
            return json.loads(text)
        except: return None

    def save_to_qdrant(self, full_text, metadata):
        """Vectorise et sauvegarde le texte brut dans Qdrant"""
        # Création du vecteur (Embedding)
        vector = self.embed_model.get_text_embedding(full_text)
        
        # Sauvegarde
        self.qdrant.upsert(
            collection_name=self.collection_name,
            points=[
                PointStruct(
                    id=str(uuid.uuid4()),
                    vector=vector,
                    payload={
                        "text": full_text, # Le texte brut pour que le chatbot puisse le lire
                        "patient_id": metadata["patient_id"],
                        "sex": metadata["sex"],
                        "age": metadata["age"],
                        "indication": metadata.get("indication", ""),
                        "findings": metadata.get("findings", "")
                    }
                )
            ]
        )
   

    def save_to_neo4j(self, data):
        # NOUVELLE REQUÊTE CYPHER (PROPRE)
        # 1. Patient a des propriétés (age, sex), pas des liens vers des nœuds
        # 2. Symptômes (issu de Indication) -> Nœud :Symptom
        # 3. Pathologies (issu de Findings) -> Nœud :Condition
        
        query = """
        MERGE (p:Patient {name: $pid})
        SET p.age = $age, p.sex = $sex, p.source = 'ReXGradient'
        
        WITH p
        FOREACH (s_name IN $symptoms | 
            MERGE (s:Symptom {name: s_name}) 
            MERGE (p)-[:PRESENTS_WITH]->(s)
        )
        
        WITH p
        FOREACH (c_name IN $conditions | 
            MERGE (c:Condition {name: c_name}) 
            MERGE (p)-[:HAS_CONDITION]->(c)
        )
        """
        try:
            with self.driver.session(database="clinical") as session:
                session.run(query, 
                            pid=f"ReX {data['patient_id']}", # Nom affiché
                            age=data['age'],
                            sex=data['sex'],
                            symptoms=data['symptoms'],
                            conditions=data['conditions'])
            print(f"✅ Sauvegardé : {data['patient_id']} (Age: {data['age']}, Sexe: {data['sex']})")
        except Exception as e:
            print(f"❌ Erreur Neo4j: {e}")

    def process_rex_dataset(self, limit=10):
        print(f"📥 Chargement du dataset (Split: train, Limite: {limit})...")
        ds = load_dataset("rajpurkarlab/ReXGradient-160K", split="train", streaming=True)
        
        count = 0
        for row in ds:
            if count >= limit: break
            
            # 1. Extraction de TOUTES les colonnes utiles
            pid = row.get('AccessionNumber', f"ReX_{count}")
            sex = row.get('PatientSex', 'Unknown')
            age = row.get('PatientAge', 'Unknown')
            
            # Textes cliniques
            indication = row.get('Indication', '')
            findings = row.get('Findings', '')
            impression = row.get('Impression', '')
            comparison = row.get('Comparison', '')  # NOUVEAU
            study_desc = row.get('StudyDescription', '') # NOUVEAU
            
            # On concatène tout pour l'analyse
            full_report = f"""
            Study: {study_desc}
            Indication: {indication}
            Comparison: {comparison}
            Findings: {findings}
            Impression: {impression}
            """
            
            if len(full_report) < 50: continue # Skip si vide

            print(f"🤖 Traitement Patient {pid} ({count+1}/{limit})...")

            # 2. Sauvegarde Sémantique (Qdrant)
            # On envoie tout le texte brut pour pouvoir faire des recherches vectorielles plus tard
            metadata = {
                "patient_id": pid, "sex": sex, "age": age,
                "indication": indication, "findings": findings
            }
            self.save_to_qdrant(full_report, metadata)
            
            # 3. Extraction Structurée (DeepSeek -> Neo4j)
            prompt = f"""
            Tu es un expert médical. Extrais les entités de ce rapport complet.
            
            Rapport complet :
            {full_report}

            TACHE : Extrais en JSON.
            - "symptoms": Ce que le patient ressent.
            - "conditions": Les diagnostics médicaux trouvés.
            
            FORMAT JSON : {{"symptoms": [], "conditions": []}}
            """
            
            try:
                response = self.llm.complete(prompt)
                data = self.extract_json(str(response))
                
                if data:
                    data['patient_id'] = pid
                    data['sex'] = sex
                    data['age'] = age
                    # Nettoyage basique
                    data['symptoms'] = [s for s in data.get('symptoms', []) if s]
                    data['conditions'] = [c for c in data.get('conditions', []) if c]
                    
                    self.save_to_neo4j(data)
                    print(f"✅ Patient {pid} synchronisé (Graph + Vector).")
                    count += 1
                else:
                    print("⚠️ JSON invalide.")
            except Exception as e:
                print(f"❌ Erreur: {e}")
if __name__ == "__main__":
    ingestor = HuggingFaceIngestor()
    ingestor.process_rex_dataset(limit=10) # Test avec 10