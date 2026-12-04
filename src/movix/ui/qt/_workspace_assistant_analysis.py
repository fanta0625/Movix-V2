"""Private Assistant surface for authorized representative-frame analysis.

Owner: ``movix.ui.qt``. This module owns one presentation surface only: the
pre-send review (whole-Asset or one local range), the local scene-change hint
summary, the analysis result and the typed failure text. It holds no state,
decodes nothing, encodes nothing, sends nothing and never writes the Project.
The panel owns the workflow and passes frozen values in; every action is an
explicit signal back to that workflow.

The surface exists because this request sends pictures. The review therefore
lists the assets, the base and added frames, the sampling strategy, the local
scene-check result, the image size, the text fields, the provider and the image
model, and states plainly that the metadata-only "no media is uploaded" note
does not apply here.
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

from movix.app._ai_scene_probe import AiSceneAnalysis
from movix.app._ai_visual_analysis import (
    CHANGE_FRAME_ROLES,
    AiVisualAnalysis,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualRangeChoice,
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
    scene_check_requested = Signal()
    local_requested = Signal(object)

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
        self.confirm_button.setProperty("movixAction", "primary")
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
        self.scene_button = QPushButton(
            self.tr("Check scene changes (local)"), self
        )
        self.scene_button.setObjectName("movix-assistant-analysis-scene-check")
        self.scene_button.clicked.connect(self.scene_check_requested.emit)
        for widget in (
            self.confirm_button,
            self.cancel_button,
            self.again_button,
            self.retry_button,
            self.scene_button,
        ):
            widget.setMinimumHeight(26)
            buttons.addWidget(widget)
        buttons.addStretch(1)
        # One bounded row per re-analyzable interval; the surface only emits
        # the frozen choice, the panel decides whether it may be requested.
        self.local_container = QWidget(self)
        self.local_container.setObjectName("movix-assistant-analysis-local-list")
        self.local_layout = QVBoxLayout(self.local_container)
        self.local_layout.setContentsMargins(0, 0, 0, 0)
        self.local_layout.setSpacing(4)
        layout.addWidget(self.title)
        layout.addWidget(self.summary)
        layout.addWidget(self.state)
        layout.addLayout(buttons)
        layout.addWidget(self.local_container)
        self.setVisible(False)

    # -- projections ---------------------------------------------------------

    def show_review(
        self,
        plan: AiVisualSamplingPlan,
        *,
        sampling: bool,
        can_confirm: bool,
        scene_probing: bool = False,
        can_check_scene: bool = False,
        note: str = "",
    ) -> None:
        """Show exactly what would be sent, before anything is sent.

        ``note`` carries a typed refusal of the local scene check or of the
        refined budget while the review itself stays the thing to confirm.
        """

        self.setVisible(True)
        self.title.setText(
            self.tr("Local re-analysis (not sent yet)")
            if plan.is_local
            else self.tr("Frame analysis (not sent yet)")
        )
        self.summary.setText(_plan_text(plan))
        if scene_probing:
            state = self.tr(
                "Checking local frame differences… nothing is uploaded by "
                "this step."
            )
        elif sampling:
            state = self.tr("Encoding the authorized frames…")
        elif plan.is_local:
            state = self.tr(
                "Nothing has been sent yet. Confirming sends only the new "
                "low-resolution frames of this range; the earlier request is "
                "not resent."
            )
        else:
            state = self.tr(
                "Nothing has been sent yet. Confirming sends the "
                "low-resolution frames listed above to the provider."
            )
        self.state.setText(f"{note}\n{state}" if note else state)
        self.confirm_button.setVisible(True)
        self.cancel_button.setVisible(True)
        self.again_button.setVisible(False)
        self.retry_button.setVisible(False)
        self.scene_button.setVisible(not plan.is_local)
        self.scene_button.setEnabled(can_check_scene and not scene_probing)
        self.confirm_button.setEnabled(can_confirm and not sampling)
        self.cancel_button.setEnabled(True)
        self._clear_local_buttons()

    def show_result(
        self,
        analysis: AiVisualAnalysis,
        status: AiVisualStatus,
        *,
        can_use: bool,
        choices: tuple[AiVisualRangeChoice, ...] = (),
        can_use_local: bool = False,
        progress: str = "",
    ) -> None:
        self.setVisible(True)
        self.title.setText(self.tr("Frame analysis (review)"))
        self.summary.setText("")
        text = _result_text(analysis, status)
        self.state.setText(f"{progress}\n{text}" if progress else text)
        self.confirm_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.again_button.setVisible(True)
        self.again_button.setEnabled(can_use)
        self.retry_button.setVisible(False)
        self.scene_button.setVisible(False)
        self._show_local_buttons(choices, can_use_local)

    def show_failure(
        self,
        failure: AiVisualError,
        *,
        retry_available: bool,
        can_retry: bool,
        detail_text: str = "",
        retained: bool = False,
    ) -> None:
        self.setVisible(True)
        self.title.setText(self.tr("Frame analysis not completed"))
        self.summary.setText("")
        lines = [analysis_error_text(failure)]
        if detail_text:
            lines.append(detail_text)
        if retained:
            lines.append(
                self.tr(
                    "The previous analysis is still available: a failed or "
                    "cancelled request never replaces it."
                )
            )
        self.state.setText("\n".join(lines))
        self.confirm_button.setVisible(False)
        self.cancel_button.setVisible(False)
        self.again_button.setVisible(True)
        self.again_button.setEnabled(True)
        self.retry_button.setVisible(retry_available)
        self.retry_button.setEnabled(retry_available and can_retry)
        self.scene_button.setVisible(False)
        self._clear_local_buttons()

    def hide_surface(self) -> None:
        self.setVisible(False)

    # -- local range actions -------------------------------------------------

    def _clear_local_buttons(self) -> None:
        while self.local_layout.count():
            item = self.local_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _show_local_buttons(
        self,
        choices: tuple[AiVisualRangeChoice, ...],
        enabled: bool,
    ) -> None:
        self._clear_local_buttons()
        for index, choice in enumerate(choices):
            start = choice.start_text
            end = choice.end_text
            button = QPushButton(
                self.tr("Re-analyze {start} - {end} s").format(
                    start=start, end=end
                ),
                self.local_container,
            )
            button.setObjectName("movix-assistant-analysis-local")
            button.setProperty("movixRangeIndex", index)
            button.setAccessibleName(
                self.tr("Re-analyze {name} from {start} to {end} s").format(
                    name=choice.asset_name, start=start, end=end
                )
            )
            button.setMinimumHeight(26)
            button.setEnabled(enabled)
            button.clicked.connect(
                lambda _checked=False, frozen=choice: (
                    self.local_requested.emit(frozen)
                )
            )
            self.local_layout.addWidget(button)
        if choices:
            note = QLabel(
                self.tr(
                    "Re-analyzing a range is a separate request: it is never "
                    "sent without confirming its own review, it never changes "
                    "the timeline, and it cannot widen the analyzed material."
                ),
                self.local_container,
            )
            note.setObjectName("movix-assistant-analysis-local-note")
            note.setWordWrap(True)
            self.local_layout.addWidget(note)


def _plan_text(plan: AiVisualSamplingPlan) -> str:
    """The pre-send review: what leaves the device, and through which model."""

    per_asset = max(
        len(
            [
                frame
                for frame in stream.frames
                if frame.role in {"first", "interior", "last"}
            ]
        )
        for stream in plan.streams
    )
    lines: list[str] = []
    if plan.is_local and plan.analysis_range is not None:
        start = format_exact_seconds(plan.analysis_range.start)
        end = format_exact_seconds(
            plan.analysis_range.start + plan.analysis_range.duration
        )
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "Local re-analysis of {name}: source {start} - {end} s. Only "
                "the new frames of this interval are sent.",
            ).format(
                name=plan.streams[0].asset_name,
                start=start,
                end=end,
            )
        )
    added = sum(
        1
        for stream in plan.streams
        for frame in stream.frames
        if frame.role in CHANGE_FRAME_ROLES
    )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Assets: {assets}. Representative frames: {frames} (up to "
            "{per_asset} per asset: the first frame, evenly spaced interior "
            "frames and the last available frame).",
        ).format(
            assets=plan.asset_count,
            frames=plan.frame_count,
            per_asset=per_asset,
        )
    )
    if not plan.is_local:
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "Frames added after the local scene check: {added}. They are "
                "the frames on both sides of the strongest suspected change, "
                "within the per-request budget.",
            ).format(added=added)
        )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Images sent: PNG stills inside {edge}x{edge} pixels, keeping the "
            "source aspect ratio. Each frame is one low-resolution still, not "
            "the video.",
        ).format(edge=plan.box_pixels)
    )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Text sent: asset and stream identifiers, display names, sampled "
            "source times, validation level and the analysis instructions.",
        )
    )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Provider: {endpoint}. Image model: {model}.",
        ).format(
            endpoint=plan.endpoint,
            model=plan.vision_model,
        )
    )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "This request uploads low-resolution pictures. The \"no media is "
            "uploaded\" note belongs to metadata-only chat and does not apply "
            "here.",
        )
    )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Deleting local copies later does not recall what the provider "
            "already received.",
        )
    )
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Frames are evidence of the sampled moments only: no audio, no "
            "whole clip and no event boundaries.",
        )
    )
    if plan.scene_hints is not None:
        lines.extend(_scene_text(plan.scene_hints))
    elif not plan.is_local:
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "Local scene check: not run yet. It decodes a few tiny stills "
                "on this machine, uploads nothing and only suggests where "
                "extra frames might help.",
            )
        )
    for stream in plan.streams:
        times = ", ".join(
            format_exact_seconds(frame.requested_time)
            for frame in stream.frames
            if frame.role not in CHANGE_FRAME_ROLES
        )
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "{name}: frames at {times} s.",
            ).format(name=stream.asset_name, times=times)
        )
        added_times = [
            format_exact_seconds(frame.requested_time)
            for frame in stream.frames
            if frame.role in CHANGE_FRAME_ROLES
        ]
        if added_times:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView",
                    "{name}: added frames at {times} s, on both sides of the "
                    "suspected change.",
                ).format(
                    name=stream.asset_name,
                    times=", ".join(added_times),
                )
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


def _scene_text(hints: AiSceneAnalysis) -> list[str]:
    """The local hint summary; a hint is never reported as a fact."""

    lines = [
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Local scene check (pixels only, nothing was uploaded): {possible} "
            "possible change(s), {stable} stable interval(s), {undecided} "
            "interval(s) that need more samples. A pixel difference is a local "
            "hint, not a confirmed scene change.",
        ).format(
            possible=hints.possible_change_count,
            stable=hints.stable_count,
            undecided=hints.undecided_count,
        )
    ]
    for stream in hints.streams:
        for hint in stream.change_hints:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView",
                    "Possible change in {name} between {before} s and {after} "
                    "s: the stills differ locally. Movix did not identify what "
                    "changed.",
                ).format(
                    name=stream.asset_name,
                    before=format_exact_seconds(hint.before_time),
                    after=format_exact_seconds(hint.after_time),
                )
            )
    return lines


def _result_text(analysis: AiVisualAnalysis, status: AiVisualStatus) -> str:
    lines: list[str] = []
    lines.append(
        QCoreApplication.translate(
            "_AssistantAnalysisView",
            "Base analysis (request {request}), generated {generated}.",
        ).format(
            request=analysis.request_id,
            generated=analysis.generated_at or "-",
        )
    )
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
                    start=item.start_text,
                    end=item.end_text,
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
    for supplement in analysis.supplements:
        start = supplement.start_text
        end = supplement.end_text
        lines.append(
            QCoreApplication.translate(
                "_AssistantAnalysisView",
                "Local re-analysis {start} - {end} s (request {request}, "
                "generated {generated}): {description}",
            ).format(
                start=start,
                end=end,
                request=supplement.request_id,
                generated=supplement.generated_at,
                description=supplement.asset.description,
            )
        )
        for evidence in supplement.asset.evidence:
            lines.append(
                QCoreApplication.translate(
                    "_AssistantAnalysisView",
                    "    Local frame {frame} at {seconds} s ({role}): {visible}",
                ).format(
                    frame=evidence.frame_id,
                    seconds=format_exact_seconds(evidence.source_time),
                    role=evidence.role,
                    visible=evidence.visible,
                )
            )
        for note in supplement.asset.limits:
            lines.append("        " + note)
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
            "heard. Rough cut uses exactly these observations, and re-analysis "
            "never edits the timeline.",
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
        "The authorized frames exceed the request budget. Narrow the scope, "
        "use a smaller local range, or reduce the number of assets; nothing "
        "was sent."
    ),
    AiVisualErrorCode.SAMPLING_FAILED: (
        "A representative frame could not be decoded locally. Nothing was "
        "sent; retry or choose other assets."
    ),
    AiVisualErrorCode.SCENE_PROBE_FAILED: (
        "The local scene check could not decode its probe stills. Nothing was "
        "sent and the review is unchanged; retry the check or analyze without "
        "it."
    ),
    AiVisualErrorCode.NO_NEW_FRAMES: (
        "This range has no frame that was not already sent, so a local "
        "re-analysis would add nothing. Choose a different range; no request "
        "was sent."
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
        "The provider suggested a range outside the analyzed interval. "
        "Nothing was accepted."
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
