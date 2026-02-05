import os
import json
import re
import asyncio
from dotenv import load_dotenv
from llama_index.llms.openai_like import OpenAILike
from neo4j import GraphDatabase

load_dotenv()

class MedicalGraphBuilder:
    def __init__(self):
        print("🔧 Initialisation MedicalGraphBuilder (Mode Complet + Traitements)...")
        
        # Fix Asyncio
        try:
            asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        
        self.neo4j_uri = os.getenv("NEO4J_URI")
        self.neo4j_user = os.getenv("NEO4J_USERNAME")
        self.neo4j_password = os.getenv("NEO4J_PASSWORD")
        self.db_name = "clinical"

        self.driver = GraphDatabase.driver(self.neo4j_uri, auth=(self.neo4j_user, self.neo4j_password))

        self.llm = OpenAILike(
            model="deepseek-chat",
            api_base="https://api.deepseek.com",
            api_key=os.getenv("DEEPSEEK_API_KEY"),
            is_chat_model=True,
            temperature=0.0
        )

    def extract_json_from_text(self, text):
        """Extraction stricte : Conditions, Symptômes ET TRAITEMENTS"""
        prompt = f"""
        Tu es un assistant médical. Analyse le rapport et extrais les données en 3 catégories distinctes.
        
        1. CONDITIONS (Maladies) : Utilise des termes standards (ex: Pneumonia, Hypertension, Diabetes).
        2. SYMPTOMS (Symptômes) : Ce que le patient ressent (ex: Cough, Fever, Pain).
        3. TREATMENTS (Traitements) : Médicaments ou procédures (ex: Antibiotics, Surgery, Chemotherapy, Ventilation).

        RÈGLES IMPORTANTES :
        - Ne mets JAMAIS 'Fever' ou 'Cough' dans TREATMENTS. Ce sont des symptômes.
        - Si aucun traitement n'est mentionné, laisse la liste vide [].
        - Standardise en Anglais (ex: 'Doliprane' -> 'Painkillers').

        Rapport :
        {text}

        Format JSON attendu :
        {{
            "patient_name": "Nom Prénom",
            "age": "XX",
            "conditions": ["Pneumonia"],
            "symptoms": ["Fever", "Cough"],
            "treatments": ["Antibiotics", "Painkillers"] 
        }}
        
        Réponse JSON uniquement :
        """
        response = self.llm.complete(prompt)
        
        try:
            json_str = str(response)
            match = re.search(r'\{.*\}', json_str, re.DOTALL)
            if match:
                return json.loads(match.group())
            return None
        except Exception as e:
            print(f"⚠️ Erreur JSON: {e}")
            return None

    def save_to_neo4j(self, data, filename):
        if not data: return

        print(f"💾 Sauvegarde : {data.get('patient_name')} (Traitements: {len(data.get('treatments', []))})")
        
        # Requête Cypher mise à jour avec les TRAITEMENTS (:Treatment)
        query = """
        MERGE (p:Patient {name: $name})
        SET p.age = $age, p.source = 'PDF_Upload', p.last_file = $filename
        
        // 1. Maladies
        WITH p
        UNWIND $conditions as cond_name
        MERGE (c:Condition {name: cond_name})
        MERGE (p)-[:HAS_CONDITION]->(c)
        
        // 2. Symptômes
        WITH p
        UNWIND $symptoms as symp_name
        MERGE (s:Symptom {name: symp_name})
        MERGE (p)-[:PRESENTS_WITH]->(s)

        // 3. Traitements (NOUVEAU !)
        WITH p
        UNWIND $treatments as treat_name
        MERGE (t:Treatment {name: treat_name})
        MERGE (p)-[:TAKES]->(t)
        """
        
        with self.driver.session(database=self.db_name) as session:
            session.run(query, 
                        name=data.get("patient_name", "Inconnu"),
                        age=data.get("age", "Unknown"),
                        conditions=data.get("conditions", []),
                        symptoms=data.get("symptoms", []),
                        treatments=data.get("treatments", []), # On passe la liste des traitements
                        filename=filename)

    def build_graph(self, documents):
        print(f"🚀 Traitement complet de {len(documents)} document(s)...")
        full_text = "\n".join([doc.text for doc in documents])
        filename = documents[0].metadata.get("filename", "upload.pdf")

        data = self.extract_json_from_text(full_text)
        
        if data:
            self.save_to_neo4j(data, filename)
            print("✅ Succès : Données insérées (Conditions, Symptômes, Traitements).")
            return True
        else:
            print("❌ Échec extraction.")
            return False