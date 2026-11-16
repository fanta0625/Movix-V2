"""Private Assistant surface for authorized representative-frame analysis.

Owner: ``movix.ui.qt``. This module owns one presentation surface only: the
pre-send review, the analysis result and the typed failure text. It holds no
state, decodes nothing, encodes nothing, sends nothing and never writes the
Project. The panel owns the workflow and passes frozen values in; every action
is an explicit signal back to that workflow.

The surface exists because this request sends pictures. The review therefore
lists the assets, the frames, the sampling strategy, the image size, the text
fields, the provider and the image model, and states plainly that the
metadata-only "no media is uploaded" note does not apply here.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from movix.app._ai_visual_analysis import (
    AiVisualAnalysis,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualSamplingPlan,
    AiVisualStatus,
    format_exact_seconds,
)


class _AssistantAnalysisView(QWidget):
    """One pre-send review and result surface, driven by the panel."""

    confirm_requested = Signal()
    cancel_requested = Signal()
    again_requested = Signal()
    retry_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-analysis")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.title = QLabel(self.tr("Frame analysis (not sent yet)"), self)
        self.title.setObjectName("movix-assistant-analysis-title")
        self.title.setWordWrap(True)
        self.summary = QLabel("", self)
        self.summary.setObjectName("movix-assistant-analysis-summary")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.state = QLabel("", self)
        self.state.setObjectName("movix-assistant-analysis-status")
        self.state.setWordWrap(True)
        self.state.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.confirm_button = QPushButton(self.tr("Confirm and analyze"), self)
        self.confirm_button.setObjectName("movix-assistant-analysis-confirm")
        self.confirm_button.clicked.connect(self.confirm_requested.emit)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.setObjectName("movix-assistant-analysis-cancel")
        self.cancel_button.clicked.connect(self.cancel_requested.emit)
        self.again_button = QPushButton(self.tr("Analyze again"), self)
        self.again_button.setObjectName("movix-assistant-analysis-again")
        self.again_button.clicked.connect(self.again_requested.emit)
        self.retry_button = QPushButton(self.tr("Retry analysis"), self)
        self.retry_button.setObjectName("movix-assistant-analysis-retry")
        self.retry_button.clicked.connect(self.retry_requested.emit)
        for widget in (
            self.confirm_button,
            self.cancel_button,
            self.again_button,
            self.retry_button,
        ):
            widget.setMinimumHeight(26)
            buttons.addWidget(widget)
        buttons.addStretch(1)
        layout.addWidget(self.title)
        layout.addWidget(self.summary)
        layout.addWidget(self.state)
        layout.addLayout(buttons)
        self.setVisible(False)

    # -- projections ---------------------------------------------------------

    def show_review(
        self,
        plan: AiVisualSamplingPlan,
        *,
        sampling: bool,
        can_confirm: bool,
    ) -> None:
        """Show exactly what would be sent, before anything is sent."""

        self.setVisible(True)
        self.title.setText(self.tr("Frame analysis (not sent yet)"))
        self.summary.setText(_plan_text(plan))
        self.state.setText(
            self.tr("Encoding the authorized frames…")
            if sampling
            else self.tr(
                "Nothing has been sent yet. Confirming sends the "
                "low-resolution frames listed above to the provider."
            )
        )
        self.confirm_button.setVisible(True)
        self.cancel_button.setVisible(True)
        self.again_button.setVisible(False)
        self.retry_button.setVisible(False)
        self.confirm_button.setEnabled(can_confirm and not sampling)
        self.cancel_button.setEnabled(True)

    def show_result(
        self,
        analysis: AiVisualAnalysis,
        status: AiVisualStatus,
        *,
        can_use: bool,
    ) -> None:
        self.setVisible(True)
        self.title.setText(self.tr("Frame analysis (review)"))
        self.summary.setText("")
        self.state.setText(_result_text(analysis, status))
        self.confirm_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.again_button.setVisible(True)
        self.retry_button.setVisible(False)
        self.again_button.setEnabled(can_use)

    def show_failure(
        self,
        failure: AiVisualError,
        *,
        retry_available: bool,
        can_retry: bool,
        detail_text: str = "",
    ) -> None:
        self.setVisible(True)
        self.title.setText(self.tr("Frame analysis not completed"))
        self.summary.setText("")
        text = analysis_error_text(failure)
        self.state.setText(
            f"{text}\n{detail_text}" if detail_text else text
        )
        self.confirm_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.again_button.setVisible(True)
        self.again_button.setEnabled(True)
        self.retry_button.setVisible(retry_available)
        self.retry_button.setEnabled(retry_available and can_retry)

    def hide_surface(self) -> None:
        self.setVisible(False)


def _plan_text(plan: AiVisualSamplingPlan) -> str:
    """The pre-send review: what leaves the device, and through which model."""

    per_asset = max(len(stream.frames) for stream in plan.streams)
    lines: list[str] = [
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Assets: {assets}. Representative frames: {frames} (up to "
            "{per_asset} per asset: the first frame, evenly spaced interior "
            "frames and the last available frame).",
        ).format(
            assets=plan.asset_count,
            frames=plan.frame_count,
            per_asset=per_asset,
        ),
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Images sent: PNG stills inside {edge}x{edge} pixels, keeping the "
            "source aspect ratio. Each frame is one low-resolution still, not "
            "the video.",
        ).format(edge=plan.box_pixels),
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Text sent: asset and stream identifiers, display names, sampled "
            "source times, validation level and the analysis instructions.",
        ),
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Provider: {endpoint}. Image model: {model}.",
        ).format(
            endpoint=plan.endpoint,
            model=plan.vision_model,
        ),
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "This request uploads low-resolution pictures. The \"no media is "
            "uploaded\" note belongs to metadata-only chat and does not apply "
            "here.",
        ),
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Deleting local copies later does not recall what the provider "
            "already received.",
        ),
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Frames are evidence of the sampled moments only: no audio, no "
            "whole clip and no event boundaries.",
        ),
    ]
    for stream in plan.streams:
        times = ", ".join(
            format_exact_seconds(frame.requested_time)
            for frame in stream.frames
        )
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "{name}: frames at {times} s.",
            ).format(name=stream.asset_name, times=times)
        )
    if plan.excluded:
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "Not analyzed ({count}): {names} - no single confirmed video "
                "stream or no known media baseline.",
            ).format(
                count=len(plan.excluded),
                names=", ".join(item.name for item in plan.excluded),
            )
        )
    return "\n".join(lines)


def _result_text(analysis: AiVisualAnalysis, status: AiVisualStatus) -> str:
    lines: list[str] = []
    for asset in analysis.assets:
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "{name} ({stream}): {description}",
            ).format(
                name=asset.asset_name,
                stream=asset.stream_id,
                description=asset.description,
            )
        )
        if asset.tags:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView",
                    "    Tags: {tags}",
                ).format(tags=", ".join(asset.tags))
            )
        for evidence in asset.evidence:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView",
                    "    Frame {frame} at {seconds} s ({role}): {visible}",
                ).format(
                    frame=evidence.frame_id,
                    seconds=format_exact_seconds(evidence.source_time),
                    role=evidence.role,
                    visible=evidence.visible,
                )
            )
        for item in asset.suggested_ranges:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView",
                    "    Suggested range {start} - {end} s: {reason}",
                ).format(
                    start=format_exact_seconds(item.source_range.start),
                    end=format_exact_seconds(
                        item.source_range.start + item.source_range.duration
                    ),
                    reason=item.reason or "",
                )
            )
        if asset.limits:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView", "    Coverage limits:"
                )
            )
            lines.extend("        " + note for note in asset.limits)
        if asset.uncertain:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView", "    Uncertain:"
                )
            )
            lines.extend("        " + note for note in asset.uncertain)
    if analysis.unsupported:
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView", "Not supported by this analysis:"
            )
        )
        lines.extend("    " + note for note in analysis.unsupported)
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Sparse stills only: the clips were not watched and no audio was "
            "heard. Rough cut uses exactly these observations.",
        )
    )
    if not status.applicable:
        lines.append(
            analysis_error_text(
                AiVisualError(status.blocked or AiVisualErrorCode.STALE)
            )
        )
    return "\n".join(lines)


_ANALYSIS_ERROR_TEXT: dict[AiVisualErrorCode, str] = {
    AiVisualErrorCode.VISION_MODEL_REQUIRED: (
        "Choose a model that documents image input in AI settings first. "
        "Movix does not switch models or providers for you."
    ),
    AiVisualErrorCode.NO_VIDEO_ASSET: (
        "No authorized asset has a confirmed video stream to analyze. Select "
        "video assets in the Media Panel and choose that scope."
    ),
    AiVisualErrorCode.ASSET_LIMIT: (
        "Too many assets for one analysis. Narrow the scope and try again."
    ),
    AiVisualErrorCode.MEDIA_NOT_READY: (
        "The media is not ready for frame sampling. Check the asset and retry."
    ),
    AiVisualErrorCode.BUDGET_EXCEEDED: (
        "The authorized frames exceed the request budget. Narrow the scope "
        "and analyze again; nothing was sent."
    ),
    AiVisualErrorCode.SAMPLING_FAILED: (
        "A representative frame could not be decoded. Nothing was sent; retry "
        "or choose other assets."
    ),
    AiVisualErrorCode.PROVIDER_FAILED: (
        "The provider request failed, so no analysis was accepted. The "
        "authorized frames were already sent for this request; Retry resends "
        "exactly those frozen frames."
    ),
    AiVisualErrorCode.RESPONSE_MISSING: (
        "The provider answered without the required JSON result. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.RESPONSE_AMBIGUOUS: (
        "The provider answered with more than one JSON block. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.RESPONSE_UNREADABLE: (
        "The provider answer could not be read as a complete result. Nothing "
        "was accepted."
    ),
    AiVisualErrorCode.SCHEMA_MISMATCH: (
        "The provider used an unknown result schema. Nothing was accepted."
    ),
    AiVisualErrorCode.UNKNOWN_FIELD: (
        "The provider returned fields Movix does not accept. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.MISSING_FIELD: (
        "The provider result is incomplete. Nothing was accepted."
    ),
    AiVisualErrorCode.FIELD_TYPE: (
        "The provider returned a value of the wrong type. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.TEXT_TOO_LONG: (
        "The provider text is too long for the review surface. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.LIST_LIMIT: (
        "The provider returned too many entries for one field. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.ASSET_UNKNOWN: (
        "The provider described an asset that is not in this project. Nothing "
        "was accepted."
    ),
    AiVisualErrorCode.ASSET_UNAUTHORIZED: (
        "The provider described an asset that was not authorized for this "
        "analysis. Nothing was accepted."
    ),
    AiVisualErrorCode.ASSET_MISSING: (
        "The provider skipped part of the authorized material. Nothing was "
        "accepted: a partial answer is not a complete analysis."
    ),
    AiVisualErrorCode.ASSET_DUPLICATE: (
        "The provider described the same asset twice. Nothing was accepted."
    ),
    AiVisualErrorCode.STREAM_UNKNOWN: (
        "The provider described an unknown stream. Nothing was accepted."
    ),
    AiVisualErrorCode.FRAME_UNKNOWN: (
        "The provider referenced a frame that was never sent. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.FRAME_MISSING: (
        "The provider did not describe every sent frame. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.FRAME_DUPLICATE: (
        "The provider described the same frame twice. Nothing was accepted."
    ),
    AiVisualErrorCode.ILLEGAL_RANGE: (
        "The provider suggested an empty or repeated source range. Nothing "
        "was accepted."
    ),
    AiVisualErrorCode.RANGE_NOT_ALIGNED: (
        "The provider suggested a range that is not on the edit frame grid. "
        "Nothing was accepted."
    ),
    AiVisualErrorCode.RANGE_OUT_OF_BOUNDS: (
        "The provider suggested a range outside the media. Nothing was "
        "accepted."
    ),
    AiVisualErrorCode.STALE: (
        "This analysis no longer matches the current media. Analyze again."
    ),
    AiVisualErrorCode.CLOSED: (
        "This assistant session is closed."
    ),
}


def analysis_error_text(error: AiVisualError) -> str:
    """One translated explanation of a typed analysis refusal."""

    source = _ANALYSIS_ERROR_TEXT.get(error.code)
    if source is None:  # pragma: no cover - closed enum above
        return error.code.value
    return QCoreApplication.translate("_AssistantAnalysisView", source)
