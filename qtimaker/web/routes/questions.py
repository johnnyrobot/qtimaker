# -*- coding: utf-8 -*-
#
# SIMPLIFIED: Docling MCP + Gemini (NO pre-filled content, NO databases)
#

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from typing import List
from pydantic import BaseModel
from ..config import UPLOAD_DIR, GEMINI_API_KEY, GEMINI_LLM_MODEL
from google import genai
import logging
import re
import json
import uuid

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/questions", tags=["questions"])


class QuestionGenerationRequest(BaseModel):
    document_id: str
    num_questions: int = 10
    question_types: List[str] = ["multiple_choice"]


@router.post("/generate")
async def generate_questions_with_docling(request: QuestionGenerationRequest):
    """
    Generate questions using Docling MCP to parse PDF + Gemini to generate questions.
    Real-time parsing, no pre-filled content!
    """
    try:
        document_id = uuid.UUID(request.document_id)
    except ValueError as exc:
        raise HTTPException(400, "Invalid document id") from exc

    try:
        doc_dir = UPLOAD_DIR / str(document_id)
        if doc_dir.is_symlink() or not doc_dir.is_dir():
            raise HTTPException(status_code=404, detail="Document not found")

        files = [
            path for path in doc_dir.iterdir()
            if not path.is_symlink() and path.is_file() and path.name != "content.md"
        ]
        if len(files) != 1:
            raise HTTPException(status_code=404, detail="Expected one document")

        (document,) = files
        content_path = doc_dir / "content.md"
        if content_path.is_symlink() or not content_path.is_file():
            raise HTTPException(status_code=404, detail="Document not found")
        content = content_path.read_text(encoding="utf-8")

        print(f"\n{'='*60}")
        print(f"GENERATING {request.num_questions} QUESTIONS FROM REAL PDF")
        print(f"File: {document.name}")
        print(f"{'='*60}\n")

        if not content or len(content) < 100:
            raise HTTPException(status_code=500, detail="Could not extract content from PDF")
        
        print(f"✓ Docling extracted {len(content)} characters\n")
        
        # STEP 2: Generate questions with Gemini
        print(f"Step 2: Generating {request.num_questions} questions with Gemini AI...")
        
        if not GEMINI_API_KEY:
            raise HTTPException(status_code=500, detail="GEMINI_API_KEY not set in .env file")

        client = genai.Client(api_key=GEMINI_API_KEY)

        # Split into chunks
        chunks = split_text_simple(content, size=3000)
        print(f"Split into {len(chunks)} chunks")
        
        # Generate questions from chunks - ensuring we get the exact number requested
        all_questions = []
        chunks_to_use = min(len(chunks), 10)  # Use up to 10 chunks
        questions_per_chunk = max(2, request.num_questions // chunks_to_use)
        
        # Add a buffer - request more than needed since Gemini might generate fewer
        target_with_buffer = int(request.num_questions * 1.3)  # Request 30% more
        
        for i, chunk in enumerate(chunks[:chunks_to_use]):
            if len(all_questions) >= target_with_buffer:
                break
            
            remaining = target_with_buffer - len(all_questions)
            num_to_gen = min(questions_per_chunk + 1, remaining)  # Request 1 extra per chunk
            
            print(f"  Chunk {i+1}/{chunks_to_use}: Requesting {num_to_gen} questions...")
            chunk_questions = await generate_with_gemini(client, chunk, num_to_gen)
            all_questions.extend(chunk_questions)
            print(f"    → Got {len(chunk_questions)} questions (total so far: {len(all_questions)})")
        
        # If we still don't have enough, generate more from the last chunk
        if len(all_questions) < request.num_questions and chunks:
            shortage = request.num_questions - len(all_questions)
            print(f"  → Generating {shortage} more questions to reach target...")
            extra_q = await generate_with_gemini(client, chunks[0], shortage)
            all_questions.extend(extra_q)
            print(f"    → Got {len(extra_q)} more questions (total: {len(all_questions)})")
        
        # Format for frontend
        formatted = []
        for idx, q in enumerate(all_questions[:request.num_questions]):
            formatted.append({
                "id": f"q{idx + 1}",
                "type": q.get("question_type", "multiple_choice"),
                "text": q.get("question_text", ""),
                "choices": q.get("choices", []),
                "correct_answer": q.get("correct_answer", 0),
                "explanation": q.get("explanation", "")
            })
        
        print(f"\n✅ SUCCESS: Generated {len(formatted)} questions from document\n")

        return JSONResponse({
            "document_id": request.document_id,
            "questions": formatted,
            "total_generated": len(formatted),
            "method": "docling_gemini",
            "message": f"Generated {len(formatted)} questions from your document"
        })

    except HTTPException:
        raise
    except Exception:
        logger.exception("Question generation failed")
        raise HTTPException(status_code=500, detail="Question generation failed")


def split_text_simple(text: str, size: int = 3000) -> List[str]:
    """Split text into manageable chunks."""
    if len(text) <= size:
        return [text]
    
    chunks = []
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
    current = ""
    
    for para in paragraphs:
        if len(current) + len(para) + 2 < size:
            current += para + "\n\n"
        else:
            if current:
                chunks.append(current.strip())
            current = para + "\n\n"
    
    if current:
        chunks.append(current.strip())
    
    return chunks if chunks else [text]


async def generate_with_gemini(client, text: str, num: int) -> List[dict]:
    """Generate questions using Gemini AI - with retry if fewer questions returned."""
    max_retries = 2
    
    for attempt in range(max_retries):
        try:
            prompt = f"""You are creating quiz questions from a document.

Generate EXACTLY {num} multiple-choice questions based on this content:

---
{text[:3000]}
---

IMPORTANT: You MUST generate {num} questions. Do not generate fewer.

Requirements:
- Create EXACTLY {num} questions (no more, no less)
- Each must have 4 answer choices
- Mark which choice is correct (index 0-3)
- Base all questions directly on the content above
- Include brief explanations citing the text

Return ONLY valid JSON (no markdown, no extra text):
{{
  "questions": [
    {{
      "question_text": "According to the textbook, what...",
      "question_type": "multiple_choice",
      "choices": ["Choice A", "Choice B", "Choice C", "Choice D"],
      "correct_answer": 1,
      "explanation": "The text states that..."
    }}
  ]
}}
"""
            
            response = client.models.generate_content(
                model=GEMINI_LLM_MODEL,
                contents=prompt,
            )
            
            # Parse response
            text_resp = response.text.strip()
            text_resp = re.sub(r'```json\s*', '', text_resp)
            text_resp = re.sub(r'```\s*', '', text_resp)
            
            match = re.search(r'\{.*\}', text_resp, re.DOTALL)
            if match:
                data = json.loads(match.group())
                questions = data.get('questions', [])
                
                # If we got fewer than requested and have retries left, try again
                if len(questions) < num and attempt < max_retries - 1:
                    print(f"    ⚠️ Only got {len(questions)}/{num}, retrying...")
                    continue
                
                return questions
            
            return []
        except Exception as e:
            print(f"    Gemini error (attempt {attempt + 1}): {e}")
            if attempt == max_retries - 1:
                return []
    
    return []

