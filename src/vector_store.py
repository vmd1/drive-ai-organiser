"""Vector database using Gemini embeddings (no local compute needed)."""
import json
from typing import Dict, List, Optional, Tuple
import numpy as np
import sqlite3
from contextlib import contextmanager
import google.generativeai as genai
from src.auth import get_gemini
from src.logger import logger


class GeminiVectorStore:
    """Store and retrieve file embeddings using Gemini's embedding API."""
    
    def __init__(self, db_path: str = "data/vectors.db"):
        self.db_path = db_path
        self.genai = get_gemini()
        self._initialize_db()
        logger.info(f"Initialized vector store at {db_path}")
    
    def _initialize_db(self):
        """Create vector store schema."""
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS file_embeddings (
                    file_id TEXT PRIMARY KEY,
                    file_name TEXT,
                    mime_type TEXT,
                    embedding BLOB,
                    content_summary TEXT,
                    parent_folder TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_file_name ON file_embeddings(file_name)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_parent_folder ON file_embeddings(parent_folder)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS folder_embeddings (
                    folder_id TEXT PRIMARY KEY,
                    folder_name TEXT,
                    embedding BLOB,
                    file_count INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
    
    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
    
    def embed_text(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> Optional[np.ndarray]:
        """Generate embedding using Gemini API (no local compute).
        
        Args:
            text: Text to embed
            task_type: One of RETRIEVAL_DOCUMENT, RETRIEVAL_QUERY, SEMANTIC_SIMILARITY
        
        Returns:
            Embedding array or None if failed
        """
        try:
            # Use Gemini's embedding model
            result = self.genai.embed_content(
                model="models/text-embedding-004",
                content=text,
                task_type=task_type
            )
            embedding = np.array(result['embedding'], dtype=np.float32)
            logger.debug(f"Generated embedding via Gemini API: {embedding.shape}")
            return embedding
        except Exception as e:
            logger.warning(f"Failed to generate embedding: {e}")
            return None
    
    def add_file(self, file_id: str, file_name: str, mime_type: str, 
                 content_summary: str, parent_folder: str = "root") -> bool:
        """Add file to vector store with embedding.
        
        Args:
            file_id: Drive file ID
            file_name: Name of file
            mime_type: MIME type
            content_summary: Text summary/content for embedding
            parent_folder: Parent folder name
        
        Returns:
            True if successful
        """
        # Create searchable text
        text_for_embedding = f"{file_name}\n{mime_type}\n{content_summary[:500]}"
        
        # Generate embedding via Gemini
        embedding = self.embed_text(text_for_embedding, task_type="RETRIEVAL_DOCUMENT")
        
        if embedding is None:
            logger.debug(f"Skipping file {file_name} - no embedding generated")
            return False
        
        # Store in database
        try:
            with self._get_connection() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO file_embeddings 
                    (file_id, file_name, mime_type, embedding, content_summary, parent_folder)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    file_id,
                    file_name,
                    mime_type,
                    embedding.tobytes(),
                    content_summary[:500],
                    parent_folder
                ))
            logger.debug(f"Indexed file: {file_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to store embedding for {file_name}: {e}")
            return False
    
    def add_folder(self, folder_id: str, folder_name: str, files: List[Tuple[str, str]]) -> bool:
        """Add folder with aggregated embedding from its files.
        
        Args:
            folder_id: Folder ID
            folder_name: Folder name
            files: List of (file_id, file_name) tuples in this folder
        
        Returns:
            True if successful
        """
        if not files:
            return False
        
        # Create folder summary
        file_names = [name for _, name in files[:20]]  # First 20 files
        folder_summary = f"Folder: {folder_name}\nContains: {', '.join(file_names)}"
        
        # Generate embedding
        embedding = self.embed_text(folder_summary, task_type="RETRIEVAL_DOCUMENT")
        
        if embedding is None:
            return False
        
        # Store
        try:
            with self._get_connection() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO folder_embeddings 
                    (folder_id, folder_name, embedding, file_count)
                    VALUES (?, ?, ?, ?)
                """, (
                    folder_id,
                    folder_name,
                    embedding.tobytes(),
                    len(files)
                ))
            logger.debug(f"Indexed folder: {folder_name} ({len(files)} files)")
            return True
        except Exception as e:
            logger.error(f"Failed to store folder embedding for {folder_name}: {e}")
            return False
    
    def search_similar_files(self, query: str, limit: int = 10, 
                            mime_type_filter: Optional[str] = None) -> List[Dict]:
        """Find semantically similar files.
        
        Args:
            query: Search query (e.g., "invoice", "photo", "meeting notes")
            limit: Max results to return
            mime_type_filter: Optional MIME type prefix to filter (e.g., "image/", "application/pdf")
        
        Returns:
            List of similar files with similarity scores
        """
        # Generate query embedding
        query_embedding = self.embed_text(query, task_type="RETRIEVAL_QUERY")
        
        if query_embedding is None:
            logger.warning(f"Could not generate embedding for query: {query}")
            return []
        
        # Fetch all embeddings and compute similarity
        try:
            with self._get_connection() as conn:
                if mime_type_filter:
                    cursor = conn.execute("""
                        SELECT file_id, file_name, mime_type, content_summary, embedding, parent_folder
                        FROM file_embeddings
                        WHERE mime_type LIKE ?
                    """, (f"{mime_type_filter}%",))
                else:
                    cursor = conn.execute("""
                        SELECT file_id, file_name, mime_type, content_summary, embedding, parent_folder
                        FROM file_embeddings
                    """)
                
                results = []
                for file_id, name, mime_type, summary, emb_bytes, parent in cursor.fetchall():
                    embedding = np.frombuffer(emb_bytes, dtype=np.float32)
                    
                    # Cosine similarity
                    similarity = float(np.dot(query_embedding, embedding) / 
                                     (np.linalg.norm(query_embedding) * np.linalg.norm(embedding)))
                    
                    results.append({
                        'file_id': file_id,
                        'name': name,
                        'mime_type': mime_type,
                        'summary': summary,
                        'parent_folder': parent,
                        'similarity': similarity
                    })
                
                # Sort by similarity and return top results
                results.sort(key=lambda x: x['similarity'], reverse=True)
                return results[:limit]
                
        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            return []
    
    def search_similar_folders(self, query: str, limit: int = 5) -> List[Dict]:
        """Find semantically similar folders.
        
        Args:
            query: Search query
            limit: Max results
        
        Returns:
            List of similar folders with scores
        """
        query_embedding = self.embed_text(query, task_type="RETRIEVAL_QUERY")
        
        if query_embedding is None:
            return []
        
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("""
                    SELECT folder_id, folder_name, embedding, file_count
                    FROM folder_embeddings
                """)
                
                results = []
                for folder_id, name, emb_bytes, file_count in cursor.fetchall():
                    embedding = np.frombuffer(emb_bytes, dtype=np.float32)
                    
                    # Cosine similarity
                    similarity = float(np.dot(query_embedding, embedding) / 
                                     (np.linalg.norm(query_embedding) * np.linalg.norm(embedding)))
                    
                    results.append({
                        'folder_id': folder_id,
                        'name': name,
                        'file_count': file_count,
                        'similarity': similarity
                    })
                
                results.sort(key=lambda x: x['similarity'], reverse=True)
                return results[:limit]
                
        except Exception as e:
            logger.error(f"Folder search failed: {e}")
            return []
    
    def get_cluster_suggestions(self, min_similarity: float = 0.7) -> List[Dict]:
        """Find clusters of similar files that should be grouped together.
        
        Args:
            min_similarity: Minimum similarity threshold (0-1)
        
        Returns:
            List of suggested clusters
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.execute("""
                    SELECT file_id, file_name, mime_type, embedding, parent_folder
                    FROM file_embeddings
                """)
                
                files = []
                for file_id, name, mime_type, emb_bytes, parent in cursor.fetchall():
                    embedding = np.frombuffer(emb_bytes, dtype=np.float32)
                    files.append({
                        'file_id': file_id,
                        'name': name,
                        'mime_type': mime_type,
                        'embedding': embedding,
                        'parent': parent
                    })
                
                # Find clusters (simple approach: check all pairs)
                clusters = []
                processed = set()
                
                for i, file1 in enumerate(files):
                    if file1['file_id'] in processed:
                        continue
                    
                    cluster = [file1]
                    
                    for j, file2 in enumerate(files[i+1:], i+1):
                        if file2['file_id'] in processed:
                            continue
                        
                        # Calculate similarity
                        similarity = float(np.dot(file1['embedding'], file2['embedding']) /
                                         (np.linalg.norm(file1['embedding']) * np.linalg.norm(file2['embedding'])))
                        
                        if similarity >= min_similarity:
                            cluster.append(file2)
                            processed.add(file2['file_id'])
                    
                    if len(cluster) > 1:  # Only suggest clusters with 2+ files
                        clusters.append({
                            'files': [{'id': f['file_id'], 'name': f['name']} for f in cluster],
                            'size': len(cluster),
                            'suggested_name': self._suggest_cluster_name(cluster)
                        })
                        for f in cluster:
                            processed.add(f['file_id'])
                
                return sorted(clusters, key=lambda x: x['size'], reverse=True)
                
        except Exception as e:
            logger.error(f"Cluster analysis failed: {e}")
            return []
    
    def _suggest_cluster_name(self, cluster: List[Dict]) -> str:
        """Suggest a name for a cluster based on common patterns."""
        names = [f['name'].lower() for f in cluster]
        
        # Find common words
        word_freq = {}
        for name in names:
            for word in name.replace('_', ' ').replace('-', ' ').split():
                if len(word) > 3:  # Skip short words
                    word_freq[word] = word_freq.get(word, 0) + 1
        
        if word_freq:
            common_word = max(word_freq.items(), key=lambda x: x[1])[0]
            return f"{common_word.title()}s"
        
        return "Similar Files"
    
    def get_stats(self) -> Dict:
        """Get vector database statistics."""
        try:
            with self._get_connection() as conn:
                file_count = conn.execute("SELECT COUNT(*) FROM file_embeddings").fetchone()[0]
                folder_count = conn.execute("SELECT COUNT(*) FROM folder_embeddings").fetchone()[0]
                
                return {
                    'files_indexed': file_count,
                    'folders_indexed': folder_count,
                    'db_path': self.db_path
                }
        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            return {'files_indexed': 0, 'folders_indexed': 0, 'db_path': self.db_path}
    
    def clear(self):
        """Clear all embeddings."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM file_embeddings")
            conn.execute("DELETE FROM folder_embeddings")
        logger.info("Vector store cleared")
