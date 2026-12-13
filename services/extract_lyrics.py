import os
import re
import concurrent.futures
from typing import Any, Dict, List, Tuple
from google import genai
from dotenv import load_dotenv

from services.transcription_service import TranscriptionService

# Tải các biến môi trường từ file .env lên
load_dotenv()

_PROMO_PATTERNS = [
    r'hãy\s+subscribe[^.!?\n]*',
    r'đăng\s*ký\s+kênh[^.!?\n]*',
    r'để\s+không\s+bỏ\s+lỡ\s+những\s+video\s+hấp\s+dẫn[^.!?\n]*',
    r'để\s+nhận\s+(?:được\s+)?các\s+video\s+này[^.!?\n]*',
    r'(?:nhớ\s+)?like\s*(?:,|và|&)?\s*share[^.!?\n]*',
    r'bật\s+(?:nút\s+)?chuông\s+thông\s+báo[^.!?\n]*',
    r'cảm\s+ơn\s+các\s+bạn\s+đã\s+(?:theo\s+dõi|xem)[^.!?\n]*',
    r'ghiền\s+mì\s+gõ',
    r'la\s+la\s+school',
]


def extract_raw_lyrics(media_path):
    """
    Bước 1: Dùng TranscriptionService (in-memory cached Whisper / faster-whisper)
    trích xuất âm thanh (ưu tiên file vocal đã tách hoặc file audio/video gốc) thành văn bản
    mà không cần nạp lại model từ ổ đĩa.
    """
    return TranscriptionService.transcribe(media_path)


def strip_promo_chatter(text: str) -> str:
    """Loại bỏ các câu quảng cáo kênh / kêu gọi subscribe phổ biến khỏi văn bản thô."""
    if not text:
        return ""
    cleaned = text
    for pat in _PROMO_PATTERNS:
        cleaned = re.sub(pat, ' ', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    cleaned = re.sub(r'^[\s\.,!\?;:\-]+|[\s,;:\-]+$', '', cleaned).strip()
    return cleaned


def is_valid_lyrics(raw_text: str, ai_text: str) -> Tuple[bool, str]:
    """
    Đánh giá văn bản Whisper thô và kết quả AI để xác định xem có lời bài hát thực sự hay không.
    Trả về: (has_lyrics: bool, clean_text: str)
    """
    if not raw_text or not raw_text.strip():
        return False, ""

    # Loại bỏ các ký tự nhiễu, nốt nhạc, dấu câu lặp lại
    cleaned_raw = re.sub(r'[\s\.\,\!\?\♪\♫\-\_\(\)\[\]\:\;\/\\\'\"]+', '', raw_text)
    if not cleaned_raw:
        return False, ""

    if not ai_text or not ai_text.strip():
        return False, ""

    ai_lower = ai_text.strip().lower()

    # Danh sách các cụm từ từ chối / giải thích thường gặp của Gemini khi không có lời bài hát
    disclaimer_phrases = [
        'không có nội dung lời bài hát',
        'không chứa lời bài hát',
        'không thể nhận diện',
        'chỉ là các tiếng',
        'chỉ là tiếng',
        'tiếng lầm bầm',
        'không có lời',
        'đoạn âm thanh không chứa',
        'phần âm thanh thô bạn cung cấp chỉ là',
        'không có bài hát',
        'không nhận diện được lời',
        'không có lời thoại',
        'đoạn văn bản cung cấp không chứa lời bài hát'
    ]
    for phrase in disclaimer_phrases:
        if phrase in ai_lower:
            return False, ""

    # Kiểm tra nếu toàn bộ câu trả lời bị bọc trong ngoặc đơn hoặc ngoặc vuông chú thích
    stripped = ai_text.strip()
    if (stripped.startswith('(') and stripped.endswith(')')) or (stripped.startswith('[') and stripped.endswith(']')):
        return False, ""

    return True, stripped


def _split_long_clause(clause: str, max_chars: int = 44, target_words: int = 8) -> List[str]:
    """Chia một vế câu dài thành các dòng cân đối theo dấu phẩy hoặc cụm từ."""
    clause = clause.strip()
    if not clause:
        return []
    if len(clause) <= max_chars and len(clause.split()) <= target_words + 2:
        return [clause]

    # Ưu tiên tách tại dấu phẩy trước nếu vế dài
    sub_parts = [p.strip() for p in re.split(r',\s*', clause) if p.strip()]
    if len(sub_parts) > 1:
        merged: List[str] = []
        buf = ""
        for p in sub_parts:
            candidate = f"{buf}, {p}" if buf else p
            if len(candidate) <= max_chars and len(candidate.split()) <= target_words + 1:
                buf = candidate
            else:
                if buf:
                    merged.append(buf)
                buf = p
        if buf:
            merged.append(buf)
        result: List[str] = []
        for item in merged:
            if len(item) <= max_chars:
                result.append(item)
            else:
                result.extend(_split_words_balanced(item, max_chars=max_chars, target_words=target_words))
        return result

    return _split_words_balanced(clause, max_chars=max_chars, target_words=target_words)


def _split_words_balanced(text: str, max_chars: int = 44, target_words: int = 8) -> List[str]:
    """Chia chuỗi từ thành các dòng đều nhau, tránh để dòng cuối bị cụt 1 từ."""
    words = text.split()
    if not words:
        return []

    lines: List[str] = []
    curr: List[str] = []
    for w in words:
        candidate = " ".join(curr + [w])
        if curr and (len(candidate) > max_chars or len(curr) >= target_words):
            lines.append(" ".join(curr))
            curr = [w]
        else:
            curr.append(w)
    if curr:
        # Cân bằng nếu dòng cuối chỉ có 1 từ ngắn và dòng trước đủ rộng
        if len(curr) == 1 and lines and len(lines[-1].split()) >= 4:
            last_words = lines[-1].split()
            moved = last_words.pop()
            lines[-1] = " ".join(last_words)
            lines.append(f"{moved} {curr[0]}")
        else:
            lines.append(" ".join(curr))
    return lines


def _alpha_chars(token: str) -> str:
    return "".join(ch for ch in token if ch.isalpha())


def _is_capital_starter(token: str) -> bool:
    stripped = token.lstrip("\"'“‘([{«")
    for ch in stripped:
        if ch.isalpha():
            return ch.isupper()
    return False


def _is_all_caps_word(token: str) -> bool:
    alpha = _alpha_chars(token)
    return len(alpha) >= 2 and alpha.isupper()


def _split_by_capital_starters(clause: str) -> List[str]:
    """
    Phát hiện từ viết hoa đầu cụm/câu bên trong văn bản chưa có dấu ngắt câu để tách dòng thơ tự nhiên.
    Bảo vệ cụm viết hoa toàn bộ (all-caps), danh từ riêng nhiều từ liên tiếp và tránh dòng cụt 1 từ.
    """
    clause = clause.strip()
    if not clause:
        return []

    words = clause.split()
    if len(words) < 4:
        return [clause]

    alpha_words = [w for w in words if len(_alpha_chars(w)) >= 2]
    if alpha_words:
        caps_ratio = sum(1 for w in alpha_words if _is_all_caps_word(w)) / len(alpha_words)
        if caps_ratio >= 0.6:
            return [clause]

    segments: List[str] = []
    curr: List[str] = [words[0]]

    for i in range(1, len(words)):
        w = words[i]
        rem = len(words) - i
        is_cap = _is_capital_starter(w) and not _is_all_caps_word(w)

        should_split = False
        if is_cap and len(curr) >= 2 and rem >= 2:
            prev_cap = _is_capital_starter(words[i - 1])
            next_cap = (i + 1 < len(words)) and _is_capital_starter(words[i + 1])

            if not prev_cap and not next_cap:
                should_split = True
            elif not prev_cap and next_cap:
                # Nếu là cặp Title-Case (vd: "Hà Nội") đứng cuối vế trước 1 câu mới bắt đầu viết hoa -> giữ dính vào vế trước
                if i + 2 < len(words) and not _is_capital_starter(words[i + 2]) and len(curr) >= 3:
                    should_split = True
            elif prev_cap and not next_cap and len(curr) >= 3:
                # Sau tên riêng Title-Case là từ viết hoa bắt đầu cụm mới (vd: "... Hà Nội Nhớ ánh mắt")
                should_split = True

        if should_split:
            segments.append(" ".join(curr))
            curr = [w]
        else:
            curr.append(w)

    if curr:
        segments.append(" ".join(curr))

    return segments


def format_lyrics_by_code(raw_lyrics: str, max_line_chars: int = 44) -> str:
    """
    Hàm xử lý & ngắt dòng lyrics hoàn toàn bằng code (không phụ thuộc API):
    1. Lọc bỏ rác quảng cáo / kêu gọi subscribe.
    2. Chuẩn hóa khoảng trắng, dấu câu.
    3. Tách câu theo dấu kết thúc câu, từ viết hoa đầu dòng và ngắt dòng thơ cân đối <= max_line_chars ký tự.
    4. Viết hoa chữ cái đầu mỗi dòng và chia khổ sau mỗi 4 dòng nếu bài dài.
    """
    if not raw_lyrics or not raw_lyrics.strip():
        return ""

    cleaned = strip_promo_chatter(raw_lyrics)
    if not cleaned:
        return ""

    valid, _ = is_valid_lyrics(cleaned, cleaned)
    if not valid:
        return ""

    # Bảo toàn ngắt dòng có sẵn nếu đầu vào đã có xuống dòng hợp lý, rồi chuẩn hóa từng đoạn
    raw_segments = re.split(r'[\n]+', cleaned)
    final_lines: List[str] = []

    for seg in raw_segments:
        seg = seg.strip()
        if not seg:
            continue
        # Tách câu theo dấu kết thúc câu (.?!;…)
        sentences = [s.strip() for s in re.split(r'(?<=[.?!;…])\s+', seg) if s.strip()]
        for sent in sentences:
            sent_clean = re.sub(r'[.?!;]+$', '', sent).strip()
            if not sent_clean:
                continue
            cap_phrases = _split_by_capital_starters(sent_clean)
            for phrase in cap_phrases:
                wrapped = _split_long_clause(phrase, max_chars=max_line_chars, target_words=8)
                for line in wrapped:
                    line = line.strip()
                    if line:
                        line = line[0].upper() + line[1:]
                        final_lines.append(line)

    if not final_lines:
        return ""

    # Nhóm khổ 4 dòng nếu tổng số dòng >= 6 để dễ đọc trên video
    if len(final_lines) >= 6:
        stanzas: List[str] = []
        for idx, line in enumerate(final_lines):
            stanzas.append(line)
            if (idx + 1) % 4 == 0 and idx < len(final_lines) - 1:
                stanzas.append("")
        return "\n".join(stanzas)

    return "\n".join(final_lines)


def evaluate_lyrics_quality(candidate_text: str, raw_text: str = "") -> Dict[str, Any]:
    """
    Kiểm tra chất lượng lyrics theo các tiêu chí khách quan để quyết định:
    - Chấp nhận kết quả API hay chạy hàm code `format_lyrics_by_code()`.
    - Phân loại video đầu ra vào `standard`, `substandard`, hoặc `no_lyrics`.
    """
    eval_raw = raw_text if raw_text and raw_text.strip() else candidate_text
    valid, cleaned_candidate = is_valid_lyrics(eval_raw, candidate_text)

    if not valid or not cleaned_candidate:
        return {
            "is_acceptable": False,
            "tier": "no_lyrics",
            "reasons": ["empty_or_invalid"],
            "line_count": 0,
            "word_count": 0,
            "char_count": 0,
            "max_line_chars": 0
        }

    lines = [ln.strip() for ln in cleaned_candidate.split('\n') if ln.strip()]
    line_count = len(lines)
    words = re.findall(r'\S+', cleaned_candidate)
    word_count = len(words)
    char_count = len(re.sub(r'\s+', '', cleaned_candidate))
    max_line_chars = max((len(ln) for ln in lines), default=0)

    reasons: List[str] = []
    lower_cand = cleaned_candidate.lower()

    # 1. Phát hiện chữ thừa / markdown từ phản hồi hội thoại của AI
    meta_markers = ['dưới đây là', 'lời bài hát được', 'văn bản đầu vào', '```', 'chỉnh sửa:']
    if any(m in lower_cand for m in meta_markers):
        reasons.append("ai_meta_chatter")

    # 2. Phát hiện lỗi dồn hết chữ vào 1 dòng
    if line_count == 1 and (char_count > 55 or word_count > 10):
        reasons.append("single_line_crammed")

    # 3. Kiểm tra tối thiểu 2 dòng
    if line_count < 2:
        reasons.append("too_few_lines")

    # 4. Kiểm tra dòng quá dài vượt khổ hiển thị
    if max_line_chars > 65:
        reasons.append("line_too_long")

    # 5. Kiểm tra quá ngắn / không đủ nội dung
    if word_count < 6 and char_count < 25:
        reasons.append("too_short")

    # 6. Kiểm tra tỉ lệ giữ từ (tính trên nền lời đã lọc rác quảng cáo)
    if raw_text and raw_text.strip():
        stripped_raw_base = strip_promo_chatter(raw_text)
        raw_words = re.findall(r'\S+', stripped_raw_base)
        if len(raw_words) >= 12 and word_count < len(raw_words) * 0.45:
            reasons.append("over_truncated")

    is_acceptable = len(reasons) == 0

    # Phân loại đầu ra cuối cùng: đạt chuẩn ('standard') hay chưa đạt ('substandard')
    has_promo_left = strip_promo_chatter(cleaned_candidate) == ""
    if has_promo_left:
        tier = "no_lyrics"
    elif (
        line_count >= 2
        and (word_count >= 6 or char_count >= 25)
        and "single_line_crammed" not in reasons
        and "line_too_long" not in reasons
        and "ai_meta_chatter" not in reasons
    ):
        tier = "standard"
    else:
        tier = "substandard"

    return {
        "is_acceptable": is_acceptable,
        "tier": tier,
        "reasons": reasons,
        "line_count": line_count,
        "word_count": word_count,
        "char_count": char_count,
        "max_line_chars": max_line_chars
    }


def _call_gemini_api(raw_lyrics: str, timeout_s: float = 8.0) -> Tuple[str, bool]:
    """Gọi Gemini API với timeout ngắn (8s). Trả về (text, called_successfully)."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("⚠️ Không tìm thấy GEMINI_API_KEY, chuyển ngay sang xử lý lyrics bằng code.")
        return "", False

    client = genai.Client(api_key=api_key)
    prompt = f"""
Bạn là một biên tập viên văn bản. Dưới đây là đoạn lời bài hát/âm thanh thô chưa được ngắt dòng do Whisper nhận diện.
Nhiệm vụ của bạn CHỈ là ngắt dòng và chia đoạn cho dễ đọc dựa trên chính văn bản đầu vào.

QUY TẮC BẮT BUỘC:
1. GIỮ NGUYÊN TỪ NGỮ ĐẦU VÀO: Không thay thế từ ngữ, không đổi nghĩa, không tự ý lấy lời đầy đủ của bài hát gốc nếu không có trong văn bản đầu vào, và không thêm bớt câu chữ mới.
2. CHỈ NGẮT DÒNG: Mỗi dòng tối đa ~8-10 từ (~45 ký tự), thêm dấu xuống dòng (\n) tại các điểm ngắt nhịp hoặc hết câu; có thể chèn một dòng trống giữa các khổ nếu bài dài.
3. LOẠI BỎ RÁC RÕ RÀNG (NẾU CÓ): Chỉ xóa các câu chào hỏi, kêu gọi đăng ký/subscribe hoặc quảng cáo kênh không thuộc lời bài hát.
4. TRẢ VỀ THUẦN VĂN BẢN: Chỉ xuất ra phần văn bản đã được ngắt dòng, không thêm lời mở đầu, giải thích hay tiêu đề. Nếu chỉ là tiếng ồn hoặc nhạc không lời, trả về rỗng.

Văn bản đầu vào:
----------------
{raw_lyrics}
----------------
"""
    models_to_try = [
        'gemini-2.5-flash',
        'gemini-2.5-flash-lite',
        'gemini-3.8-flash',
        'gemini-3.6-flash',
        'gemini-3-flash-preview',
        'gemini-3.5-flash-lite'
    ]

    def _call():
        for model_name in models_to_try:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                )
                cleaned_text = response.text.strip() if response.text else ""
                if cleaned_text:
                    return cleaned_text, True
            except Exception:
                continue
        return "", False

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_call)
    try:
        res = future.result(timeout=timeout_s)
        executor.shutdown(wait=False)
        return res
    except concurrent.futures.TimeoutError:
        print(f"⏱️ [Gemini AI] Quá thời gian chờ ({timeout_s}s), chuyển ngay sang xử lý lyrics bằng code...")
        executor.shutdown(wait=False, cancel_futures=True)
        return "", False
    except Exception as e:
        print(f"⚠️ [Gemini AI] Lỗi gọi API ({e}), chuyển sang xử lý lyrics bằng code...")
        executor.shutdown(wait=False)
        return "", False


def refine_lyrics_hybrid(raw_lyrics: str, api_timeout: float = 8.0) -> Dict[str, Any]:
    """
    Quy trình Hybrid không phụ thuộc API:
    1. Kiểm tra đầu vào thô (rỗng/nhiễu -> 'no_lyrics').
    2. Thử Gemini API (timeout 8s) -> Kiểm tra chất lượng với `evaluate_lyrics_quality()`.
    3. Nếu API lỗi, timeout hoặc không đạt tiêu chí -> Tự động xử lý ngay bằng `format_lyrics_by_code()`.
    4. Đánh giá lại thành phẩm để phân loại `quality_tier` ('standard' | 'substandard' | 'no_lyrics').
    """
    if not raw_lyrics or not raw_lyrics.strip():
        report = evaluate_lyrics_quality("", "")
        return {
            "full_lyrics": "",
            "lyric_source": "None",
            "quality_tier": "no_lyrics",
            "quality_report": report,
            "has_lyrics": False
        }

    is_raw_valid, _ = is_valid_lyrics(raw_lyrics, raw_lyrics)
    if not is_raw_valid:
        report = evaluate_lyrics_quality("", raw_lyrics)
        return {
            "full_lyrics": "",
            "lyric_source": "None",
            "quality_tier": "no_lyrics",
            "quality_report": report,
            "has_lyrics": False
        }

    ai_text, api_ok = _call_gemini_api(raw_lyrics, timeout_s=api_timeout)

    if api_ok and ai_text:
        api_eval = evaluate_lyrics_quality(ai_text, raw_lyrics)
        if api_eval["tier"] == "no_lyrics":
            return {
                "full_lyrics": "",
                "lyric_source": "None",
                "quality_tier": "no_lyrics",
                "quality_report": api_eval,
                "has_lyrics": False
            }
        if api_eval["is_acceptable"]:
            return {
                "full_lyrics": ai_text.strip(),
                "lyric_source": "AI",
                "quality_tier": api_eval["tier"],
                "quality_report": api_eval,
                "has_lyrics": True
            }
        print(f"🔍 [QualityGate] Lyrics từ API chưa đạt chuẩn ({', '.join(api_eval['reasons'])}), chuyển sang hàm xử lý bằng code...")

    # Fallback bằng code thuần (không chờ API)
    code_lyrics = format_lyrics_by_code(raw_lyrics)
    if not code_lyrics:
        report = evaluate_lyrics_quality("", raw_lyrics)
        return {
            "full_lyrics": "",
            "lyric_source": "None",
            "quality_tier": "no_lyrics",
            "quality_report": report,
            "has_lyrics": False
        }

    code_eval = evaluate_lyrics_quality(code_lyrics, raw_lyrics)
    if code_eval["tier"] == "no_lyrics":
        return {
            "full_lyrics": "",
            "lyric_source": "None",
            "quality_tier": "no_lyrics",
            "quality_report": code_eval,
            "has_lyrics": False
        }

    return {
        "full_lyrics": code_lyrics,
        "lyric_source": "Code",
        "quality_tier": code_eval["tier"],
        "quality_report": code_eval,
        "has_lyrics": True
    }


def clean_lyrics_with_ai(raw_lyrics):
    """
    Hàm tương thích ngược: Trả về tuple (lyrics_đã_xử_lý, nguồn_gốc) với nguồn là 'AI', 'Code', hoặc 'None'.
    """
    res = refine_lyrics_hybrid(raw_lyrics)
    return res["full_lyrics"], res["lyric_source"]


def get_first_line(lyrics_text, max_length=100, min_length=50):
    """
    Bước 3: Lấy câu đầu (hoặc gộp thêm câu tiếp theo nếu quá ngắn) và giới hạn ký tự.
    Cắt theo từ hoàn chỉnh cuối cùng nằm trong phạm vi max_length.
    """
    if not lyrics_text:
        return ""

    # Lọc ra danh sách các dòng có nội dung
    lines = [line.strip() for line in lyrics_text.split('\n') if line.strip()]
    if not lines:
        return lyrics_text.strip()

    # Gom các câu lại với nhau cho đến khi đạt độ dài tối thiểu (min_length) hoặc hết dòng
    combined_text = ""
    for line in lines:
        if not combined_text:
            combined_text = line
        else:
            if len(combined_text) < min_length:
                combined_text += ". " + line
            else:
                break

    # Nếu đoạn text gộp lại vẫn vượt quá giới hạn max_length thì tiến hành cắt gọn theo từ
    if len(combined_text) > max_length:
        truncated = combined_text[:max_length]
        last_space = truncated.rfind(' ')
        if last_space != -1:
            truncated = truncated[:last_space]
        combined_text = truncated.strip() + "..."

    return combined_text


def process_video_to_perfect_lyrics(video_path, max_length=100):
    """
    Hàm tổng hợp chính: Trích xuất -> Hybrid AI + Code -> Đánh giá chất lượng -> Lấy câu đầu tiên.
    """
    raw_text = extract_raw_lyrics(video_path)
    if not raw_text:
        return {
            "first_line": "",
            "full_lyrics": "",
            "source": "None",
            "quality_tier": "no_lyrics",
            "has_lyrics": False
        }

    refined = refine_lyrics_hybrid(raw_text)
    short_title = get_first_line(refined["full_lyrics"], max_length) if refined["has_lyrics"] else ""

    return {
        "first_line": short_title,
        "full_lyrics": refined["full_lyrics"],
        "source": refined["lyric_source"],
        "quality_tier": refined["quality_tier"],
        "quality_report": refined["quality_report"],
        "has_lyrics": refined["has_lyrics"]
    }


if __name__ == "__main__":
    test_text = "Là hai sinh linh trót quen thân thế gian\nThế nhưng dở dang, giấu anh vào trang"
    print(get_first_line(test_text, 100, 50))
