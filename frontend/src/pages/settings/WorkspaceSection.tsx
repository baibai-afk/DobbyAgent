import { FolderOpen } from "lucide-react";
import { FieldLabel } from "../../components/ui";
import { useI18n } from "../../context/LocaleContext";

export function WorkspaceSection({
  workspaceInput,
  setWorkspaceInput,
  workspaceRoot,
  recentWorkspaces,
  onPickFolder,
  onApply,
}: {
  workspaceInput: string;
  setWorkspaceInput: (value: string) => void;
  workspaceRoot: string;
  recentWorkspaces: string[];
  onPickFolder: () => void;
  onApply: (path: string) => void;
}) {
  const { t } = useI18n();
  return (
    <section className="card p-4 space-y-3">
      <h3 className="text-sm font-medium">{t("settings.sections.workspace")}</h3>
      <p className="text-xs text-muted">
        {t("settings.workspaceSection.description")}
      </p>
      <label className="block text-sm">
        <FieldLabel>{t("settings.workspaceSection.currentPath")}</FieldLabel>
        <input
          className="input mt-1 font-mono text-xs"
          value={workspaceInput}
          onChange={(e) => setWorkspaceInput(e.target.value)}
          placeholder="D:\projects\my-app"
        />
      </label>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-sm flex items-center gap-1" onClick={() => void onPickFolder()}>
          <FolderOpen className="w-3.5 h-3.5" /> {t("settings.workspaceSection.chooseFolder")}
        </button>
        <button
          type="button"
          className="btn-sm"
          onClick={() => void onApply(workspaceInput)}
          disabled={!workspaceInput.trim() || workspaceInput.trim() === workspaceRoot}
        >
          {t("settings.workspaceSection.applyPath")}
        </button>
      </div>
      {recentWorkspaces.length > 0 && (
        <div className="space-y-1">
          <div className="text-xs text-muted">{t("settings.workspaceSection.recent")}</div>
          {recentWorkspaces.map((path) => (
            <button
              key={path}
              type="button"
              className={`block w-full text-left text-xs font-mono truncate px-2 py-1.5 rounded-control border transition-colors ${
                path === workspaceRoot
                  ? "item-selected"
                  : "border border-border hover:bg-card-elevated text-foreground-muted"
              }`}
              title={path}
              onClick={() => void onApply(path)}
            >
              {path}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
