"""Simulated Edge AI LPR and Face Recognition pipeline (non-hardware placeholder for Windows/CI)."""

from runtime.models import FaceDetectionResult, PlateDetectionResult


class SimulatedAiPipeline:
    """Generates deterministic plate and face detection results without real camera hardware."""

    is_simulated: bool = True

    def detect_license_plate(
        self,
        plate_number: str,
        *,
        confidence: float = 0.96,
        snapshot_image_path: str = "gates/sim_plate.jpg",
    ) -> PlateDetectionResult:
        return PlateDetectionResult(
            plate_number=plate_number.strip().upper(),
            confidence=confidence,
            snapshot_image_path=snapshot_image_path,
            simulated=True,
        )

    def detect_face(
        self,
        *,
        consent_active: bool,
        account_hint_id: int | None = None,
        confidence: float = 0.92,
    ) -> FaceDetectionResult:
        # Never emit biometric match when user consent is not active.
        if not consent_active:
            return FaceDetectionResult(
                detected=False,
                confidence=0.0,
                account_hint_id=None,
                simulated=True,
            )
        return FaceDetectionResult(
            detected=True,
            confidence=confidence,
            account_hint_id=account_hint_id,
            simulated=True,
        )
