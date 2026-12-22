import os
import cv2
import base64
import numpy as np
import cloudinary
import cloudinary.uploader
import cloudinary.utils
from app.core.config import settings
from app.core.logging import logger

# Initialize Cloudinary configuration
cloudinary.config(
    cloud_name=settings.CLOUDINARY_CLOUD_NAME,
    api_key=settings.CLOUDINARY_API_KEY,
    api_secret=settings.CLOUDINARY_API_SECRET,
    secure=True
)

def upload_student_photo_to_cloudinary(
    image_input,
    student_id: int,
    roll_number: str = ""
) -> str | None:
    """
    Uploads a student's front-side facial photo to Cloudinary.
    Accepts:
      - base64 data URI string ("data:image/jpeg;base64,...")
      - OpenCV BGR numpy array
      - raw bytes
      - file path string
    Returns:
      The HTTPS Cloudinary secure URL with face-centered square cropping and auto-optimization.
    """
    try:
        data_to_upload = None

        if isinstance(image_input, np.ndarray):
            # Encode OpenCV numpy array to JPEG base64
            success, buffer = cv2.imencode(".jpg", image_input)
            if success:
                b64 = base64.b64encode(buffer).decode("utf-8")
                data_to_upload = f"data:image/jpeg;base64,{b64}"
        elif isinstance(image_input, str):
            if image_input.startswith("data:image") or os.path.exists(image_input):
                data_to_upload = image_input
            elif len(image_input) > 200:
                data_to_upload = f"data:image/jpeg;base64,{image_input}"
        elif isinstance(image_input, bytes):
            b64 = base64.b64encode(image_input).decode("utf-8")
            data_to_upload = f"data:image/jpeg;base64,{b64}"

        if not data_to_upload:
            logger.warning(f"Cloudinary: invalid image input for student {student_id}")
            return None

        public_id = f"student_{student_id}"
        folder = "cctv_attendance_ledger/student_photos"

        upload_result = cloudinary.uploader.upload(
            data_to_upload,
            public_id=public_id,
            folder=folder,
            overwrite=True,
            resource_type="image",
            context=f"student_id={student_id}|roll_number={roll_number}"
        )

        full_public_id = upload_result.get("public_id")
        secure_url = upload_result.get("secure_url")

        # Deliver full, clear, uncropped image with automatic format & quality optimization
        try:
            optimized_url, _ = cloudinary.utils.cloudinary_url(
                full_public_id,
                fetch_format="auto",
                quality="auto:best",
                secure=True
            )
            if optimized_url:
                logger.info(f"Cloudinary upload successful for student {student_id}: {optimized_url}")
                return optimized_url
        except Exception as e:
            logger.warning(f"Could not build optimized Cloudinary URL: {e}")

        logger.info(f"Cloudinary upload successful for student {student_id}: {secure_url}")
        return secure_url

    except Exception as exc:
        logger.error(f"Cloudinary upload failed for student {student_id}: {exc}")
        return None


def upload_unrecognized_face_to_cloudinary(
    image_input,
    tag: str = "unknown"
) -> tuple[str | None, str | None]:
    """
    Uploads an unrecognized face snapshot directly to Cloudinary CDN (no local disk writes).
    Returns:
      (secure_url, public_id) tuple, or (None, None) on failure.
    """
    import time
    try:
        data_to_upload = None
        if isinstance(image_input, np.ndarray):
            success, buffer = cv2.imencode(".jpg", image_input, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            if success:
                b64 = base64.b64encode(buffer).decode("utf-8")
                data_to_upload = f"data:image/jpeg;base64,{b64}"
        elif isinstance(image_input, str):
            data_to_upload = image_input if image_input.startswith("data:image") else f"data:image/jpeg;base64,{image_input}"
        elif isinstance(image_input, bytes):
            b64 = base64.b64encode(image_input).decode("utf-8")
            data_to_upload = f"data:image/jpeg;base64,{b64}"

        if not data_to_upload:
            return None, None

        safe_tag = "".join(ch for ch in tag if ch.isalnum() or ch in ("_", "-"))[:30] or "unknown"
        public_id = f"unrec_{safe_tag}_{int(time.time() * 1000)}"
        folder = "cctv_attendance_ledger/unrecognized_faces"

        upload_result = cloudinary.uploader.upload(
            data_to_upload,
            public_id=public_id,
            folder=folder,
            resource_type="image",
            overwrite=True,
        )
        full_public_id = upload_result.get("public_id")
        secure_url = upload_result.get("secure_url")
        if full_public_id:
            try:
                opt_url, _ = cloudinary.utils.cloudinary_url(
                    full_public_id,
                    fetch_format="auto",
                    quality="auto:best",
                    secure=True,
                )
                if opt_url:
                    logger.info(f"Unrecognized face uploaded to Cloudinary: {opt_url}")
                    return opt_url, full_public_id
            except Exception:
                pass
        logger.info(f"Unrecognized face uploaded to Cloudinary: {secure_url}")
        return secure_url, full_public_id
    except Exception as exc:
        logger.error(f"Cloudinary unrecognized face upload failed: {exc}")
        return None, None


def delete_cloudinary_image(public_id_or_url: str | None) -> bool:
    """Delete an image asset from Cloudinary by public_id or secure URL."""
    if not public_id_or_url:
        return False
    try:
        public_id = public_id_or_url.strip()
        if public_id.startswith("http"):
            # Extract public_id from standard Cloudinary URL .../upload/(v12345/)?<public_id>.<ext>
            import re
            m = re.search(r"/upload/(?:[^/]+/)*?(?:v\d+/)?(cctv_attendance_ledger/.+?)(?:\.[a-zA-Z0-9]+)?(?:\?.*)?$", public_id)
            if not m:
                logger.warning(f"Could not extract Cloudinary public_id from URL: {public_id}")
                return False
            public_id = m.group(1)

        res = cloudinary.uploader.destroy(public_id, resource_type="image", invalidate=True)
        ok = res.get("result") in ("ok", "not found")
        logger.info(f"Cloudinary destroy '{public_id}' -> {res}")
        return ok
    except Exception as exc:
        logger.error(f"Cloudinary delete failed for '{public_id_or_url}': {exc}")
        return False
