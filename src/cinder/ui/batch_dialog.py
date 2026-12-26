from collections.abc import Callable

from gi.repository import Adw, Gtk

from cinder.core.runner import Batch, Outcome
from cinder.ui.session import Session


@Gtk.Template(resource_path="/io/github/hfzwhd/Cinder/batch_dialog.ui")
class BatchDialog(Adw.Dialog):
    """Shows what a batch will run, then runs it once the user agrees."""

    __gtype_name__ = "CinderBatchDialog"

    stack = Gtk.Template.Child()
    summary = Gtk.Template.Child()
    commands = Gtk.Template.Child()
    cancel_button = Gtk.Template.Child()
    apply_button = Gtk.Template.Child()
    progress = Gtk.Template.Child()
    progress_label = Gtk.Template.Child()

    def __init__(
        self, session: Session, batch: Batch, done: Callable[[Outcome], None]
    ) -> None:
        super().__init__(title=batch.title)
        self._session = session
        self._batch = batch
        self._done = done
        text = (
            "Cinder saves a snapshot, then runs exactly these commands. "
            "If one fails, it stops there."
        )
        if batch.skipped:
            text += (
                f"\n\nThese are protected, so they stay on: {', '.join(batch.skipped)}."
            )
        self.summary.set_label(text)
        self.commands.get_buffer().set_text(
            "\n".join(step.command for step in batch.steps)
        )
        self.apply_button.set_sensitive(bool(batch.steps))

    @Gtk.Template.Callback()
    def on_cancel_clicked(self, _button: Gtk.Button) -> None:
        self.close()

    @Gtk.Template.Callback()
    def on_apply_clicked(self, _button: Gtk.Button) -> None:
        self.set_can_close(False)
        self.cancel_button.set_visible(False)
        self.apply_button.set_visible(False)
        self.stack.set_visible_child_name("progress")
        self._session.run(
            self._batch, self._show_progress, self._finished, self._refused
        )

    def _show_progress(self, done: int, total: int) -> None:
        self.progress.set_fraction(done / total)
        self.progress_label.set_label(
            f"Command {done + 1} of {total}"
            if done < total
            else "Waiting for the tablet to save…"
        )

    def _finished(self, outcome: Outcome) -> None:
        self.force_close()
        self._done(outcome)

    def _refused(self, error: Exception) -> None:
        window = self.get_root()
        self.force_close()
        dialog = Adw.AlertDialog(heading="Nothing Was Changed", body=str(error))
        dialog.add_response("close", "Close")
        dialog.present(window)
