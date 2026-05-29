export default function ChatToggle({ open, onToggle }) {
  return (
    <div className={`chat-shell ${open ? "open" : ""}`}>
      <button className="chat-toggle" onClick={onToggle} type="button">
        Assistant (coming soon)
      </button>
      {open ? (
        <div className="chat-panel">
          <p className="eyebrow">Not available yet</p>
          <h3>Ask questions about the fleet</h3>
          <p>
            A guided assistant for this map is planned. For now, use the fleet list, filters, and vessel details panel
            to explore.
          </p>
        </div>
      ) : null}
    </div>
  );
}
