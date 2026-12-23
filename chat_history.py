"""
chat_history.py
-------------------------------------------------------------------------
"Chat History" page: every question the user asked (about a report, or a
general health question) and every answer, saved in MySQL and shown here.

Opening the page shows ALL conversations straight away (no filter dropdown).
Each question is labelled with the report it was about, or "General question".

Needs: table `chat_messages` and db.save_chat_message / db.get_user_chat /
db.delete_user_chat.
-------------------------------------------------------------------------
"""

import streamlit as st

import db
import theme


def _when(ts) -> str:
    return ts.strftime("%d %b %Y, %H:%M") if ts else ""


def _context(m: dict, emoji: bool = True) -> str:
    if m["report_id"] and m["file_name"]:
        return f"📄 {m['file_name']}" if emoji else f"Report: {m['file_name']}"
    return "🩺 General question" if emoji else "General question"


def _as_text(msgs: list) -> str:
    lines = ["MY CHAT HISTORY", "=" * 40, ""]
    for m in msgs:
        who = "You" if m["role"] == "user" else "Assistant"
        lines.append(f"[{_when(m['created_at'])}] {who} ({_context(m, emoji=False)})")
        lines.append(m["content"])
        lines.append("")
    return "\n".join(lines)


def render_chat_history_page():
    uid = st.session_state.user_id
    theme.page_header("Chat History",
                      "Every question you asked and every answer you received.", "💬")

    try:
        msgs = db.get_user_chat(uid)
    except db.DatabaseError as exc:
        st.error(f"⚠️ Could not load your chat history: {exc}")
        return

    if not msgs:
        st.info("No chat history yet. Ask a question about a report, or a general health "
                "question, on the Upload & Analyze page and it will appear here.")
        return

    # ---- the whole conversation, grouped by day ------------------------------
    questions = sum(1 for m in msgs if m["role"] == "user")
    st.caption(f"{questions} question(s), oldest first.")

    last_day = None
    for m in msgs:
        day = m["created_at"].strftime("%d %b %Y") if m["created_at"] else ""
        if day != last_day:
            st.markdown(f"**{day}**")
            last_day = day
        with st.chat_message(m["role"]):
            if m["role"] == "user":
                st.caption(f"{_when(m['created_at'])}  ·  {_context(m)}")
            st.write(m["content"])

    st.divider()
    st.download_button("⬇️ Download this chat history (.txt)", data=_as_text(msgs),
                       file_name="my_chat_history.txt", mime="text/plain",
                       key="dl_chat_history")

    # ---- clear -----------------------------------------------------------------
    with st.expander("🗑️ Clear my chat history"):
        st.warning("This deletes every saved question and answer. Your uploaded reports "
                   "are NOT deleted. It cannot be undone.")
        ok = st.checkbox("Yes, delete my whole chat history", key="clear_chat_ok")
        if st.button("Delete chat history", type="primary", disabled=not ok,
                     key="clear_chat_btn"):
            try:
                db.delete_user_chat(uid)
            except db.DatabaseError as exc:
                st.error(f"⚠️ Could not delete your chat history: {exc}")
                return
            db.log_activity(uid, "clear_chat", "chat history cleared")
            st.session_state.chat_history = []
            st.session_state.general_chat_history = []
            st.session_state.pop("clear_chat_ok", None)
            st.session_state.flash = "Chat history deleted."
            st.rerun()