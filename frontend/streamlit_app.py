"""Interface française Streamlit, cliente de l'API DevSupport AI."""

from __future__ import annotations

import httpx
import streamlit as st

st.set_page_config(page_title="DevSupport AI", page_icon="🛠️", layout="wide")


def api_request(method: str, path: str, *, body=None, files=None, admin_key=""):
    base_url = st.session_state.get("api_url", "http://127.0.0.1:8000/api/v1").rstrip("/")
    headers = {"X-Admin-API-Key": admin_key} if admin_key else {}
    try:
        response = httpx.request(
            method,
            f"{base_url}{path}",
            json=body,
            files=files,
            headers=headers,
            timeout=90,
        )
        response.raise_for_status()
        return response.json() if response.content else True
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text
        st.error(f"L'API a répondu {exc.response.status_code} : {detail}")
    except httpx.HTTPError as exc:
        st.error(f"Impossible de joindre l'API : {exc}")
    return None


def show_answer(answer: dict) -> None:
    if not answer:
        st.info("Aucune réponse à afficher.")
        return
    if answer.get("abstained"):
        st.warning(answer.get("summary", "Les preuves sont insuffisantes."))
    else:
        st.subheader("Résumé")
        st.write(answer.get("summary", ""))
    for title, key in (
        ("Faits rapportés par les sources", "facts"),
        ("Hypothèses à vérifier", "hypotheses"),
        ("Vérifications recommandées", "checks"),
        ("Procédures pertinentes", "procedures"),
        ("Informations manquantes", "missing_information"),
    ):
        values = answer.get(key, [])
        if values:
            st.markdown(f"**{title}**")
            for value in values:
                st.markdown(f"- {value}")
    st.markdown(f"**Incertitude :** {answer.get('uncertainty', 'Non précisée')}")
    citations = answer.get("citations", [])
    if citations:
        st.markdown("**Sources**")
        for citation in citations:
            location = f", page {citation['page_number']}" if citation.get("page_number") else ""
            st.caption(f"{citation['source']}{location} · {citation['chunk_id']}")
            st.code(citation.get("excerpt", ""), language="text")


st.title("DevSupport AI")
st.caption("Assistant local pour l'investigation d'incidents techniques")

with st.sidebar:
    st.header("Connexion")
    api_url = st.text_input("URL de l'API", "http://127.0.0.1:8000/api/v1")
    admin_key = st.text_input("Jeton d'administration", type="password")
    st.session_state["api_url"] = api_url
    page = st.radio(
        "Navigation",
        ["Accueil", "Documents", "Recherche", "Nouvel incident", "Historique"],
    )

if page == "Accueil":
    st.subheader("Bienvenue")
    st.write(
        "Importez vos runbooks et journaux, puis recherchez des éléments utiles à l'analyse. "
        "Les réponses citent les passages récupérés et indiquent leur niveau d'incertitude."
    )
    health = api_request("GET", "/health", admin_key=admin_key)
    if health:
        st.success("API connectée")
    st.info("Commencez par importer vos documents dans la page Documents.")

elif page == "Documents":
    st.subheader("Base documentaire")
    health = api_request("GET", "/health", admin_key=admin_key)
    upload_limit = health.get("upload_limit_mb", 20) if health else 20
    uploaded = st.file_uploader(
        "Importer un document",
        type=["pdf", "md", "txt", "log"],
        max_upload_size=upload_limit,
    )
    if uploaded and st.button("Importer et indexer", type="primary"):
        result = api_request(
            "POST",
            "/documents",
            files={
                "file": (
                    uploaded.name,
                    uploaded.getvalue(),
                    uploaded.type or "application/octet-stream",
                )
            },
            admin_key=admin_key,
        )
        if result:
            st.success(f"Document indexé : {result['filename']} ({result['size_bytes']} octets)")
    documents = api_request("GET", "/documents", admin_key=admin_key)
    if documents is not None:
        if not documents:
            st.info("Aucun document importé.")
        for document in documents:
            col_info, col_action = st.columns([5, 1])
            col_info.write(f"**{document['filename']}** · {document['size_bytes']} octets")
            if col_action.button("Supprimer", key=f"delete-{document['document_id']}"):
                deleted = api_request(
                    "DELETE", f"/documents/{document['document_id']}", admin_key=admin_key
                )
                if deleted is not None:
                    st.rerun()

elif page == "Recherche":
    st.subheader("Recherche et diagnostic")
    with st.form("search-form"):
        query = st.text_area(
            "Question ou symptômes",
            height=130,
            placeholder="Ex. SQLSTATE 53300 après le déploiement",
        )
        submitted = st.form_submit_button("Analyser", type="primary")
    if submitted:
        if len(query.strip()) < 3:
            st.warning("Décrivez le problème en quelques mots.")
        else:
            with st.spinner("Recherche dans les documents…"):
                response = api_request("POST", "/search", body={"query": query})
            if response:
                show_answer(response)

elif page == "Nouvel incident":
    st.subheader("Créer et analyser un incident")
    with st.form("incident-form"):
        title = st.text_input("Titre")
        description = st.text_area("Symptômes observés", height=150)
        service = st.text_input("Service", placeholder="api, postgres, deployment…")
        severity = st.selectbox("Gravité", ["low", "medium", "high", "critical"], index=2)
        submitted = st.form_submit_button("Créer et lancer l'analyse", type="primary")
    if submitted:
        incident = api_request(
            "POST",
            "/incidents",
            body={
                "title": title,
                "description": description,
                "service": service,
                "severity": severity,
            },
        )
        if incident:
            with st.spinner("Analyse de l'incident…"):
                result = api_request("POST", f"/incidents/{incident['id']}/analyze")
            if result:
                st.success(f"Incident enregistré : {incident['id']}")
                show_answer(result.get("analysis"))

elif page == "Historique":
    st.subheader("Historique des incidents")
    incidents = api_request("GET", "/incidents", admin_key=admin_key)
    if incidents is not None:
        if not incidents:
            st.info("Aucun incident enregistré.")
        for incident in incidents:
            label = (
                f"{incident['title']} · {incident['service']} · "
                f"{incident['status']} · {incident['severity']}"
            )
            with st.expander(label):
                st.write(incident["description"])
                if incident.get("analysis"):
                    show_answer(incident["analysis"])
                with st.form(f"feedback-{incident['id']}"):
                    status = st.selectbox(
                        "État du diagnostic",
                        ["unresolved", "confirmed", "rejected"],
                        index=["unresolved", "confirmed", "rejected"].index(incident["status"])
                        if incident["status"] in {"unresolved", "confirmed", "rejected"}
                        else 0,
                    )
                    feedback = st.slider("Pertinence (1 à 5)", min_value=1, max_value=5, value=3)
                    saved = st.form_submit_button("Enregistrer le retour")
                if saved:
                    api_request(
                        "PATCH",
                        f"/incidents/{incident['id']}",
                        body={"status": status, "feedback": feedback},
                        admin_key=admin_key,
                    )
                    st.rerun()
