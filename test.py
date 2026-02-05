import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient
from neo4j import GraphDatabase
from llama_index.embeddings.huggingface import HuggingFaceEmbedding

load_dotenv()

# 1. Connexion aux bases
qdrant = QdrantClient(url="http://localhost:6333")
neo4j_driver = GraphDatabase.driver(
    os.getenv("NEO4J_URI"), 
    auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD"))
)
embed_model = HuggingFaceEmbedding(model_name="intfloat/multilingual-e5-small")

def hybrid_search(query_text):
    print(f"\n🔎 Question : '{query_text}'")
    
    # A. Recherche Sémantique (Qdrant)
    query_vector = embed_model.get_text_embedding(query_text)
    
    hits = qdrant.query_points(
        collection_name="rex_clinical_notes",
        query=query_vector,
        limit=3
    ).points
    
    print(f"   ↳ {len(hits)} résultats trouvés dans les notes vectorielles.\n")

    # B. Enrichissement Structuré (Neo4j)
    for hit in hits:
        patient_id = hit.payload['patient_id']
        score = hit.score
        excerpt = hit.payload['text'][:100] + "..." # Début du texte trouvé
        
        # On interroge Neo4j pour avoir les infos structurées de CE patient
        with neo4j_driver.session(database="clinical") as session:
            result = session.run("""
                MATCH (p:Patient {name: $pid})
                OPTIONAL MATCH (p)-[:HAS_CONDITION]->(c)
                RETURN p.age as age, p.sex as sex, collect(c.name) as conditions
            """, pid=f"ReX {patient_id}").single()
            
            if result:
                print(f"🏥 Patient : {patient_id} (Score: {score:.4f})")
                print(f"   📄 Extrait Note : {excerpt}")
                print(f"   📊 Données Neo4j : {result['age']} ans, {result['sex']}")
                print(f"   💊 Maladies connues : {result['conditions']}")
                print("-" * 50)

# Testons avec une question floue !
if __name__ == "__main__":
    # Essayez de changer la question ici
    hybrid_search("shows signs of heart enlargement or cardiomegaly")