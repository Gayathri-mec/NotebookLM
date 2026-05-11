import os
import io
import re
import base64
import tempfile
import json
import chromadb
import litellm
import requests
from flask import Flask, render_template, request, jsonify, Response, stream_with_context
from flask_cors import CORS
from dotenv import load_dotenv
from flask_migrate import Migrate
from model import db, Notebook, Source, Message
from change_to_rag import pdf_to_vector, youtube_to_text

load_dotenv()

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "YOUR_ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # George — change to any voice ID you like

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
litellm.api_base = OLLAMA_BASE_URL

MODEL = "ollama/gpt-oss:120b-cloud"
OLLAMA_MODEL = "nomic-embed-text:latest"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHROMA_DIR = os.path.join(BASE_DIR, "chroma_db")

chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)

app = Flask(__name__)
CORS(app)

DB_HOST     = os.getenv("DB_HOST",     "localhost")
DB_PASSWORD = os.getenv("DB_PASSWORD", "12345")
DB_NAME     = os.getenv("DB_NAME",     "notebooklm")
app.config['SQLALCHEMY_DATABASE_URI'] = f'mysql+pymysql://root:{DB_PASSWORD}@{DB_HOST}/{DB_NAME}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
migrate = Migrate(app, db)

def load_notebooks():
    # Query directly — avoids SQLAlchemy relationship cache entirely
    result = {}
    notebooks = db.session.execute(
        db.select(Notebook)
    ).scalars().all()
    for nb in notebooks:
        # Direct query on Source table — always reads fresh from DB
        sources = db.session.execute(
            db.select(Source.collection_name)
            .where(Source.notebook_id == nb.id)
            .where(Source.include == 1)
        ).scalars().all()
        result[nb.name] = list(sources)
    return result

def load_important():
    return [nb.id for nb in Notebook.query.filter_by(is_important=True).all()]

def embed_query(question):
    res = requests.post(
        f"{OLLAMA_BASE_URL}/api/embeddings",
        json={"model": OLLAMA_MODEL, "prompt": question}
    )
    return res.json()["embedding"]

def retrieve_from_all_collections(question: str, notebook_name: str) -> list[dict]:
    query_embedding = embed_query(question)
    results = []

    notebooks = load_notebooks()
    collection_names = notebooks.get(notebook_name, [])

    for name in collection_names:
        collection = chroma_client.get_collection(name)
        res = collection.query(
            query_embeddings=[query_embedding],
            n_results=2,
            include=["documents", "metadatas", "distances"]
        )
        for doc, distance in zip(res["documents"][0], res["distances"][0]):
            results.append({
                "source": name,
                "text": doc,
                "score": 1 - distance 
            })
    results.sort(key=lambda x: x["score"], reverse=True)
    print(f"Total relevant chunks: {len(results)}")
    return results



def user_query(question, notebook_name):
    chunks = retrieve_from_all_collections(question, notebook_name)
    if not chunks:
        return {"status": "not_found", "text": "NO_RELEVANT_CONTENT"}

    context = ""
    for chunk in chunks[:4]:
        context += f"[Source: {chunk['source']}]\n{chunk['text']}\n\n"

    return {"status": "success", "text": context}


def system_inst():
    return """You are a knowledge assistant that answers ONLY from provided sources.

Rules:
1. If text is "NO_RELEVANT_CONTENT" → reply exactly:
   "I don't have information about that in this notebook."
2. Never answer from your own training knowledge
3. Always mention the source name in your answer
Code Formatting Rules (STRICTLY FOLLOW):
4. If the answer contains code, ALWAYS structure your response in this exact order:
   - First: A one-line intro sentence
   - Second: The complete code block using proper markdown syntax
   - Third: Step-by-step explanation of the code

5. Code blocks MUST always use this exact format:
```python
   # your code here
```

6. NEVER mix code inside explanation paragraphs
7. NEVER show partial code — always show the complete working code first
8. After the code block, explain each part clearly with numbered steps"""

SYSTEM_INSTRUCTION = system_inst()

def ask_from_web(question, notebook_name):
    result = user_query(question, notebook_name)
    context = result["text"]

    history = get_history(notebook_name)
    history.append({"role": "user", "content": question})

    augmented_system = SYSTEM_INSTRUCTION + f"\n\nRelevant context from sources:\n{context}"

    response = litellm.completion(
        model=MODEL,
        messages=[{"role": "system", "content": augmented_system}] + history,
    )

    answer = response.choices[0].message.content
    save_message(notebook_name, "user", question)
    assistant_msg = save_message(notebook_name, "assistant", answer)

    return answer, assistant_msg.id  

def get_history(notebook_name):
    nb = Notebook.query.filter_by(name=notebook_name).first()
    if not nb:
        return []
    return [{"role": m.role, "content": m.content} for m in nb.messages]

def save_message(notebook_name, role, content):
    nb = Notebook.query.filter_by(name=notebook_name).first()
    if nb:
        msg = Message(notebook_id=nb.id, role=role, content=content)
        db.session.add(msg)
        db.session.commit()
        return msg  
    return None

def notebookoverview(notebook_name):
    notebooks = load_notebooks()
    collection_names = notebooks.get(notebook_name, [])
    if not collection_names:
        return None
    all_text = ""
    for name in collection_names:
        collection = chroma_client.get_collection(name)
        res = collection.get(limit=5, include=["documents"])
        sample_text = "\n".join(res["documents"])
        all_text += f"{sample_text}\n\n"

    prompt = f"""You are a knowledge assistant.
    Read all the following content from multiple sources and write a single cohesive paragraph (4-6 sentences).
    after the overview can you recomments the question from the source 
    Rules:
    - Write as ONE combined paragraph only
    - Do NOT mention source names or split by source
    - Do NOT use bullet points, headers, or bold text
    - Highlight the main topics covered across all sources
    - Be concise and natural, like a book summary
    
    Content:
    {all_text[:3000]}"""

    response = litellm.completion(
        model=MODEL,
        messages=[{"role": "system", "content": prompt}]
    )

    return response.choices[0].message.content.strip()


@app.route("/")
def home():
    return render_template("index.html")

@app.route("/notebook/<int:id>")
def notebook_page(id):
    return render_template("notebook.html")

@app.route("/api/notebooks", methods=["GET"])
def get_notebooks():
    notebooks = Notebook.query.all()
    result = {}
    for nb in notebooks:
        result[nb.id] = {
            "name":    nb.name,
            "sources": [
                {
                    "collection_name": s.collection_name,
                    "source_type": s.source_type ,
                    "id":              s.id,       
                    "include":         s.include    
                }
                for s in nb.sources
            ]
        }
    return jsonify(result)

@app.route("/api/notebooks", methods=["POST"])
def create_notebook():
    data = request.json
    name = data.get("name", "").strip()
    if name == "":
        name = "Undefined"
    nb = Notebook(name=name)
    db.session.add(nb)
    db.session.commit()
    return jsonify({"success": True, "id": nb.id, "name": nb.name})

@app.route("/api/notebooks/<int:id>/rename", methods=["POST"])
def rename_notebook(id):
    new_name = request.json.get("new_name", "").strip()
    if not new_name:
        return jsonify({"error": "Name required"}), 400
    nb = Notebook.query.get(id)
    if not nb:
        return jsonify({"error": "Not found"}), 404
    if Notebook.query.filter_by(name=new_name).first():
        return jsonify({"error": "Already exists"}), 409
    nb.name = new_name
    db.session.commit()
    return jsonify({"success": True})

@app.route("/api/notebooks/<int:id>", methods=["DELETE"])
def delete_notebook(id):
    nb = Notebook.query.get(id)
    if nb:
        db.session.delete(nb)
        db.session.commit()
    return jsonify({"success": True})

@app.route("/api/notebooks/<int:id>/overview", methods=["GET"])
def notebook_overview(id):
    nb = Notebook.query.get(id)
    if not nb:
        return jsonify({"overview": None})
    if nb.overview:
        return jsonify({"overview": nb.overview})
    
    overview = notebookoverview(nb.name)
    nb.overview = overview
    db.session.commit()
    return jsonify({"overview": overview})

@app.route("/api/important", methods=["GET"])
def get_important():
    return jsonify(load_important())

@app.route("/api/important/<int:id>", methods=["POST"])
def toggle_important_route(id):
    nb = Notebook.query.get(id)
    if not nb:
        return jsonify({"error": "Not found"}), 404
    nb.is_important = not nb.is_important
    db.session.commit()
    return jsonify({"important": load_important()})



@app.route("/add_source", methods=["POST"])
def add_source():
    data        = request.json
    notebook_id = data.get("notebook_id")
    source_type = data.get("type")  
    value       = data.get("value")

    nb = db.session.get(Notebook, notebook_id)
    if not nb:
        return jsonify({"error": "Notebook not found"}), 404

    if source_type == "youtube":
        collection = youtube_to_text(value)
    elif source_type == "pdf":
        collection = pdf_to_vector(value)
    else:
        return jsonify({"error": "Invalid source type"}), 400

    src = Source(
        notebook_id     = nb.id,
        collection_name = collection.name,
        source_type     = source_type,
        source_value    = value
    )
    db.session.add(src)
    nb.overview = None
    db.session.commit()
    return jsonify({"message": "Source added", "collection": collection.name})

@app.route("/api/sources/<int:source_id>/toggle", methods=["POST"])
def toggle_source(source_id):
    src = Source.query.get(source_id)
    if not src:
        return jsonify({"error": "Not found"}), 404
    src.include = 0 if src.include else 1
    db.session.commit()
    db.session.expire(src)   # expire THIS object so next read hits DB
    include_val = db.session.get(Source, source_id).include
    return jsonify({"id": src.id, "include": include_val})

def elevenlabs_tts_chunk(text: str) -> str | None:
    """Send one sentence to ElevenLabs, return base64 mp3. Returns None on error."""
    clean = re.sub(r"```[\s\S]*?```", "code block.", text)
    clean = re.sub(r"\[.*?\]\(.*?\)", "", clean)
    clean = re.sub(r"[#*`_~>]", "", clean)
    clean = " ".join(clean.split()).strip()
    if len(clean) < 5:
        return None
    try:
        resp = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}",
            headers={
                "xi-api-key": ELEVENLABS_API_KEY,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
            json={
                "text": clean,
                "model_id": "eleven_turbo_v2_5",   # lowest latency model
                "voice_settings": {
                    "stability": 0.4,
                    "similarity_boost": 0.8,
                    "style": 0.0,
                    "use_speaker_boost": True
                }
            },
            timeout=8
        )
        if resp.status_code == 200:
            return base64.b64encode(resp.content).decode("utf-8")
        else:
            print(f"ElevenLabs error {resp.status_code}: {resp.text[:200]}")
            return None
    except Exception as e:
        print(f"ElevenLabs request failed: {e}")
        return None


@app.route("/ask", methods=["POST"])
def ask_question():
    data        = request.json
    question    = data.get("question")
    notebook_id = data.get("notebook_id")

    nb = db.session.get(Notebook, notebook_id)
    if not nb:
        return jsonify({"error": "Notebook not found"}), 404

    result = user_query(question, nb.name)
    context = result["text"]
    history = get_history(nb.name)
    history.append({"role": "user", "content": question})
    augmented_system = SYSTEM_INSTRUCTION + f"\n\nRelevant context from sources:\n{context}"

    def generate():
        full_answer  = ""
        sentence_buf = ""
        endings      = {'.', '!', '?'}

        try:
            stream = litellm.completion(
                model=MODEL,
                messages=[{"role": "system", "content": augmented_system}] + history,
                stream=True
            )

            for chunk in stream:
                token = chunk.choices[0].delta.content or ""
                if not token:
                    continue

                full_answer  += token
                sentence_buf += token

                yield f"data: {json.dumps({'type': 'text', 'token': token})}\n\n"
                if sentence_buf.rstrip()[-1:] in endings and len(sentence_buf.strip()) > 20:
                    sentence     = sentence_buf.strip()
                    sentence_buf = ""
                    audio_b64    = elevenlabs_tts_chunk(sentence)
                    if audio_b64:
                        yield f"data: {json.dumps({'type': 'audio', 'audio': audio_b64})}\n\n"

            # Flush remaining text
            if sentence_buf.strip() and len(sentence_buf.strip()) > 5:
                audio_b64 = elevenlabs_tts_chunk(sentence_buf.strip())
                if audio_b64:
                    yield f"data: {json.dumps({'type': 'audio', 'audio': audio_b64})}\n\n"

            # Save to DB
            save_message(nb.name, "user", question)
            assistant_msg = save_message(nb.name, "assistant", full_answer)
            msg_id = assistant_msg.id if assistant_msg else None
            yield f"data: {json.dumps({'type': 'done', 'message_id': msg_id})}\n\n"

        except Exception as e:
            print(f"Stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )

@app.route("/upload_pdf", methods=["POST"])
def upload_pdf():
    file        = request.files.get("file")
    notebook_id = request.form.get("notebook_id")

    if not file or not notebook_id:
        return jsonify({"error": "Missing file or notebook"}), 400

    nb = db.session.get(Notebook, notebook_id)
    if not nb:
        return jsonify({"error": "Notebook not found"}), 404

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    try:
        file.save(tmp.name)
        tmp.close()
        collection = pdf_to_vector(tmp.name)
    finally:
        os.remove(tmp.name)

    src = Source(
        notebook_id     = nb.id,
        collection_name = collection.name,
        source_type     = "pdf",
        source_value    = file.filename
    )
    db.session.add(src)
    nb.overview = None
    db.session.commit()
    return jsonify({"message": "PDF added", "collection": collection.name})


@app.route("/api/notebooks/<int:id>/autoname", methods=["POST"])
def autoname_notebook(id):
    nb = Notebook.query.get(id)
    if not nb:
        return jsonify({"error": "Not found"}), 404
    if nb.name != "Undefined":
        return jsonify({"name": nb.name})

    if not nb.sources:
        return jsonify({"error": "No sources"}), 400

    first_source = nb.sources[0].collection_name

    try:
        collection = chroma_client.get_collection(first_source)
        res = collection.get(limit=5, include=["documents"])
        sample_text = "\n".join(res["documents"])
    except Exception as e:
        return jsonify({"error": f"ChromaDB error: {str(e)}"}), 500

    prompt = f"""Based on the following content, generate a short and descriptive notebook name.
        Rules:
        - Maximum 5 words
        - No quotes, no punctuation
        - Plain text only
        - Just the name, nothing else

        Content:
            { sample_text[:1000]}"""

    response = litellm.completion(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}]
    )
    generated_name = response.choices[0].message.content.strip()

    existing = Notebook.query.filter_by(name=generated_name).first()
    if existing and existing.id != id:
        generated_name = f"{generated_name} {id}"

    nb.name = generated_name
    db.session.commit()

    return jsonify({"success": True, "name": generated_name})

@app.route("/api/notebooks/<int:id>/history", methods=["GET"])
def get_notebook_history(id):
    nb = Notebook.query.get(id)
    if not nb:
        return jsonify({"history": []})
    history = [
        {
            "role":    m.role,
            "content": m.content,
            "id":      m.id       
        }
        for m in nb.messages
    ]
    return jsonify({"history": history})

@app.route('/api/notebooks/<int:notebook_id>/saved', methods=['GET'])
def get_saved_notes(notebook_id):
    saved = Message.query.filter_by(
        notebook_id=notebook_id,
        role="assistant",
        save_notes=True
    ).order_by(Message.id.desc()).all()

    return jsonify({
        "notes": [
            {
                "id": m.id,
                "content": m.content,
                "created_at": str(m.id)   
            }
            for m in saved
        ]
    })

@app.route('/api/messages/<int:message_id>/check',methods=['GET'])
def check_saved(message_id):
    message = db.session.get(Message, message_id)
    if not message:
        return jsonify({"error": "Message not found"}), 404
    status = False
    if message.save_notes:
        status = True
    return jsonify({
        "id":          message.id,
        "status":   status,
    }), 200


@app.route('/api/messages/<int:message_id>/save', methods=['PATCH'])
def toggle_save(message_id):
    message = db.session.get(Message, message_id) 
    
    if not message:
        return jsonify({"error": "Message not found"}), 404
    if not message.save_notes:
        message.save_notes = not message.save_notes
    db.session.commit()

    return jsonify({
        "id":          message.id,
        "save_notes":  message.save_notes,
        "message":     "Saved!" if message.save_notes else "Unsaved!"
    }), 200

if __name__ == "__main__":
    app.run(debug=True)