import os
import re
import requests
import chromadb
import yt_dlp
from PyPDF2 import PdfReader
from youtube_transcript_api import YouTubeTranscriptApi


OLLAMA_URL = "http://localhost:11434/api/embeddings"
OLLAMA_MODEL = "nomic-embed-text:latest"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHROMA_DIR = os.path.join(BASE_DIR, "chroma_db")

def sanitize_collection_name(name: str) -> str:
    name = name.replace(" ", "_")
    name = re.sub(r"[^a-zA-Z0-9._-]", "", name)
    name = name.strip("_.-")
    name = name[:512]

    if len(name) < 3:
        name = name + "_01"
    
    return name

    
def get_video_id(url):
    pattern = r"(?:v=|\/)([0-9A-Za-z_-]{11})"
    match = re.search(pattern, url)
    return match.group(1) if match else None


def pdf_to_text(filepath):

    reader = PdfReader(filepath)

    text = ""

    for page in reader.pages:
        page_text = page.extract_text()

        if page_text:
            text += page_text + "\n"

    return text


def pdf_to_vector(filepath):

    text = pdf_to_text(filepath)

    filename = os.path.basename(filepath)

    name = re.sub(r'[^a-zA-Z0-9._-]', '_', filename)
    collection_name = f"pdf_{name}"

    collection = store_in_chroma(text, collection_name)

    return collection


def embed_texts(texts):
    embeddings = []

    for t in texts:
        res = requests.post(
            OLLAMA_URL,
            json={"model": OLLAMA_MODEL, "prompt": t}
        )
        embeddings.append(res.json()["embedding"])

    return embeddings


def chunk_text(text, size=500, overlap=100):
    chunks = []

    for i in range(0, len(text), size - overlap):
        chunks.append(text[i:i+size])

    return chunks


def youtube_to_text(url):

    video_id = get_video_id(url)

    if not video_id:
        raise ValueError("Invalid YouTube URL")

    api = YouTubeTranscriptApi()

    transcript_list = api.list(video_id)
    available = [t.language_code for t in transcript_list]
    print(f"Available languages: {available}")

    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        info = ydl.extract_info(url, download=False)

    data = {
        "title": info["title"],
        "description": info["description"],
        "channel": info["uploader"],
        "views": info["view_count"],
        "duration": info["duration"]
    }
    transcript = api.fetch(video_id, languages=available)
    full_text = " ".join([t.text for t in transcript])
    full_text += f"""
        Video Title: {data['title']}
        Description: {data['description']}
        Channel: {data['channel']}
        Views: {data['views']}
        Duration: {data['duration']}
        """

    safe_title = re.sub(r'[^a-zA-Z0-9._-]', '_', data["title"])
    safe_title = sanitize_collection_name(safe_title)
    collection = store_in_chroma(full_text, safe_title)
    return collection



def store_in_chroma(text, collection_name):

    client = chromadb.PersistentClient(path=CHROMA_DIR)

    collection = client.get_or_create_collection(
        collection_name,
        metadata={"hnsw:space": "cosine"}  
    )

    chunks = chunk_text(text)

    embeddings = embed_texts(chunks)

    ids = [str(i) for i in range(len(chunks))]

    collection.add(
        documents=chunks,
        embeddings=embeddings,
        ids=ids
    )

    print(f"Stored {len(chunks)} chunks")

    return collection


if __name__ == "__main__":
    source = input("Enter source type (youtube/pdf): ")

    if source == "youtube":
        url = input("Enter YouTube URL: ")
        youtube_to_text(url)
    elif source == "pdf":
        filepath = input("Enter PDF path: ")
        pdf_to_vector(filepath)
    print("ChromaDB ready 🚀")