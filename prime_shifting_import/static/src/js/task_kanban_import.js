/** @odoo-module **/
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { onMounted, onPatched, onWillUnmount } from "@odoo/owl";
import { kanbanView } from "@web/views/kanban/kanban_view";

const viewsRegistry = registry.category("views");
const baseView = viewsRegistry.contains("project_task_kanban")
    ? viewsRegistry.get("project_task_kanban")
    : kanbanView;
const BaseController = baseView.Controller;

export class PrimeShiftingKanbanController extends BaseController {
    setup() {
        super.setup(...arguments);
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.actionService = useService("action");
        this._importBtn = null;
        this._cleanBtn = null;
        onMounted(() => this._injectImportButton());
        onPatched(() => this._injectImportButton());
        onWillUnmount(() => this._removeImportButton());
    }

    _injectImportButton() {
        const panel = document.querySelector(".o_control_panel .o_cp_buttons");
        if (!panel) {
            return;
        }
        if (this._importBtn && panel.contains(this._importBtn)) {
            return;
        }
        this._removeImportButton();
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-secondary ms-1 o_prime_shifting_import_btn";
        btn.innerHTML = '<i class="fa fa-upload me-1"></i> Import';
        btn.addEventListener("click", () => this.onClickImport());
        const newBtn = panel.querySelector(".o-kanban-button-new");
        if (newBtn && newBtn.parentNode) {
            newBtn.parentNode.insertBefore(btn, newBtn.nextSibling);
        } else {
            panel.appendChild(btn);
        }
        const btn2 = document.createElement("button");
        btn2.type = "button";
        btn2.className = "btn btn-secondary ms-1 o_prime_shifting_clean_btn";
        btn2.innerHTML = '<i class="fa fa-magic me-1"></i> Clean Data';
        btn2.addEventListener("click", () => this.onClickCleanData());
        btn.parentNode.insertBefore(btn2, btn.nextSibling);
        this._cleanBtn = btn2;
        this._importBtn = btn;
    }

    _removeImportButton() {
        if (this._cleanBtn) {
            this._cleanBtn.remove();
            this._cleanBtn = null;
        }
        if (this._importBtn) {
            this._importBtn.remove();
            this._importBtn = null;
        }
    }

    _projectId() {
        const ctx = this.props.context || {};
        return ctx.default_project_id || ctx.active_id || false;
    }

    async onClickCleanData() {
        try {
            const res = await this.orm.call(
                "prime.shifting.task.import",
                "move_open_to_data_cleaning",
                [this._projectId(), true]
            );
            if (!res.count) {
                this.notification.add(
                    `No cards to move. Open has ${res.open_total} card(s); ${res.no_customer} without a customer were skipped.`,
                    { type: "info" }
                );
                return;
            }
            const ok = window.confirm(
                `${res.count} card(s) in Open will move to "${res.target}":\n` +
                `- ${res.no_device} customer(s) with no device\n` +
                `- ${res.all_off} customer(s) whose devices are all off\n` +
                `(${res.no_customer} card(s) without a customer stay in Open)\n\nContinue?`
            );
            if (!ok) {
                return;
            }
            const done = await this.orm.call(
                "prime.shifting.task.import",
                "move_open_to_data_cleaning",
                [this._projectId(), false]
            );
            this.notification.add(
                `Moved ${done.count} card(s) to "${done.target}".`,
                { type: "success" }
            );
            await this._reloadBoard();
        } catch (e) {
            const message = (e.data && e.data.message) || e.message || "Failed";
            this.notification.add(message, { type: "danger", sticky: true });
        }
    }

    onClickImport() {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = ".csv,.xlsx,.xlsm,.txt";
        input.onchange = () => {
            const file = input.files[0];
            if (file) {
                this._uploadFile(file);
            }
        };
        input.click();
    }

    _uploadFile(file) {
        const reader = new FileReader();
        reader.onload = async () => {
            const b64 = reader.result.split(",")[1];
            const ctx = this.props.context || {};
            const projectId = ctx.default_project_id || ctx.active_id || false;
            try {
                const res = await this.orm.call(
                    "prime.shifting.task.import",
                    "import_file",
                    [file.name, b64, projectId]
                );
                let msg = `Created ${res.created} task(s) in "${res.stage}".`;
                if (res.skipped.length) {
                    msg += ` Skipped ${res.skipped.length} already existing.`;
                }
                if (res.failed.length) {
                    msg += ` ${res.failed.length} could not be created: ${res.failed.join("; ")}`;
                }
                this.notification.add(msg, {
                    type: res.failed.length ? "warning" : "success",
                    sticky: res.skipped.length > 0 || res.failed.length > 0,
                });
                await this._reloadBoard();
            } catch (e) {
                const message = (e.data && e.data.message) || e.message || "Import failed";
                this.notification.add(message, { type: "danger", sticky: true });
            }
        };
        reader.readAsDataURL(file);
    }

    async _reloadBoard() {
        try {
            await this.actionService.doAction("soft_reload");
        } catch (err) {
            if (this.model && this.model.load) {
                await this.model.load();
            }
            this.render(true);
        }
    }
}

viewsRegistry.add("prime_shifting_task_kanban", {
    ...baseView,
    Controller: PrimeShiftingKanbanController,
});