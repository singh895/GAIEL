import streamlit as st
import pandas as pd
import requests
import json
import plotly.graph_objects as go
import plotly.express as px
from sqlalchemy import create_engine, text

# --- 1. CONFIGURATION & DATABASE SETUP ---
DB_HOST = st.secrets["host"]
DB_NAME = st.secrets["name"]
DB_USER = st.secrets["user"]
DB_PASS = st.secrets["pass"]
DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:5432/{DB_NAME}"
engine = create_engine(DATABASE_URL)

st.set_page_config(page_title="GAIEL Research Portal", layout="wide")

# --- 2. CORE FUNCTIONS ---

def render_pentagon_chart(scores_list):
    categories = ['Anticipatory', 'Normative', 'Strategic', 'Systems-Aware', 'Reflective']
    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(r=scores_list, theta=categories, fill='toself', name='Cognitive Profile'))
    fig.update_layout(polar=dict(radialaxis=dict(visible=True, range=[0, 5])), showlegend=False, title="Session Cognitive Alignment")
    st.plotly_chart(fig)

def save_puzzle_to_rds(puzzle_text):
    try:
        clean_json = puzzle_text.strip()
        if clean_json.startswith("```"):
            clean_json = clean_json.split("```")[1]
            if clean_json.startswith("json"): clean_json = clean_json[4:]
        
        data = json.loads(clean_json)
        with engine.connect() as conn:
            conn.execute(text("""
                INSERT INTO custom_puzzles (name, config_json, is_active)
                VALUES (:name, :config, TRUE)
                ON CONFLICT (name) DO UPDATE SET config_json = :config
            """), {"name": data['title'], "config": json.dumps(data)})
            conn.commit()
        st.success(f"✅ Puzzle '{data['title']}' is now live!")
    except Exception as e:
        st.error(f"Save Failed. AI output was: {puzzle_text[:100]}... Error: {e}")

def call_gaiel_ai(task, state, action, persona, reflection_text=None, extra_context=None):
    API_URL = "https://44mmbg8qx8.execute-api.us-east-2.amazonaws.com/gaiel-ai-engine"
    payload = {
        "task": task, "state": state, "action": action, 
        "persona": persona, "reflection_text": reflection_text,
        "extra_context": extra_context 
    }
    try:
        response = requests.post(API_URL, json=payload, timeout=15)
        return response.json().get("ai_result")
    except: return "The advisor is processing your decision..."

# --- 3. UI LAYOUT ---
st.title("⚡ GAIEL: Adaptive Research Platform")
tabs = st.tabs(["👨‍🏫 Instructor Dashboard", "🎓 Student Simulator", "📊 Class Analytics"])

# --- TAB 1: INSTRUCTOR DASHBOARD ---
with tabs[0]:
    st.header("🏗️ AI Puzzle Architect")
    st.info("Design a scenario. The AI will generate the context, the exact question, and the hidden target solution.")
    
    if "messages" not in st.session_state: st.session_state.messages = []
    for msg in st.session_state.messages: st.chat_message(msg["role"]).write(msg["content"])

    if prompt := st.chat_input("Describe your puzzle (e.g., 'A circuit where target resistance is 4 Ohms')"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        st.chat_message("user").write(prompt)
        with st.spinner("AI Architect is designing..."):
            # Architect now includes a 'target_solution_summary'
            instr = (f"Design a JSON puzzle for: {prompt}. Return ONLY raw JSON with keys: "
                     "'title', 'role', 'user_guide', 'assessment_question', 'target_solution_summary'.")
            puzzle_draft = call_gaiel_ai("create_puzzle", {}, {}, "Architect", instr)
            st.session_state.last_draft = puzzle_draft 
        st.session_state.messages.append({"role": "assistant", "content": puzzle_draft})
        st.chat_message("assistant").write(puzzle_draft)

    if "last_draft" in st.session_state:
        if st.button("✅ Approve & Publish"):
            save_puzzle_to_rds(st.session_state.last_draft)
            del st.session_state.last_draft
            st.rerun()

# --- TAB 2: STUDENT SIMULATOR ---
with tabs[1]:
    user_email = st.sidebar.text_input("Student Email", "test@purdue.edu")
    if 'game_active' not in st.session_state:
        st.session_state.game_active, st.session_state.turn, st.session_state.history, st.session_state.scores, st.session_state.show_eval = False, 1, [], [], False

    if not st.session_state.game_active and not st.session_state.show_eval:
        with engine.connect() as conn:
            custom_puzzles = pd.read_sql("SELECT name, config_json FROM custom_puzzles", conn)
        raw_options = ["SDG 11: Smart Grid", "Ethics: Lab Safety"] + custom_puzzles['name'].tolist()
        options = sorted(list(set(raw_options))) 
        choice = st.selectbox("Scenario", options)
        
        if st.button("🚀 Begin Session"):
            st.session_state.game_active = True
            if choice not in ["SDG 11: Smart Grid", "Ethics: Lab Safety"]:
                row = custom_puzzles[custom_puzzles['name'] == choice].iloc[0]
                st.session_state.config = row['config_json'] if isinstance(row['config_json'], dict) else json.loads(row['config_json'])
            else:
                st.session_state.config = {"title": choice, "user_guide": "Balance system trade-offs.", "role": "Senior Advisor", "assessment_question": "Explain your proposed strategy.", "target_solution_summary": "Balance equity with funding."}
            st.rerun()

    if st.session_state.game_active:
        st.subheader(f"📍 Objective: {st.session_state.config['title']}")
        st.info(f"**Role:** {st.session_state.config['role']}\n\n**Guide:** {st.session_state.config['user_guide']}")
        
        # Display the Instructor's specific question
        st.markdown(f"### ❓ {st.session_state.config.get('assessment_question', 'Enter your response:')}")
        
        # Text-only input
        reasoning = st.text_area(f"Your Analysis (Attempt {st.session_state.turn}/2):", key=f"r{st.session_state.turn}", height=200)
        
        if st.button("Submit Reflection & Analysis"):
            with st.spinner("🧠 Analyzing systems thinking depth..."):
                # Use target solution to grade the text response
                ctx = f"Benchmark Solution: {st.session_state.config.get('target_solution_summary')}"
                score_json = call_gaiel_ai("score", {}, {}, st.session_state.config['role'], reasoning, extra_context=ctx)
                
                try:
                    clean_scores = json.loads(score_json.replace("```json", "").replace("```", "").strip())
                    st.session_state.current_pentagon = [clean_scores.get(c, 1) for c in ['Anticipatory', 'Normative', 'Strategic', 'Systems-Aware', 'Reflective']]
                    main_score = clean_scores.get('Strategic', 1)
                except:
                    st.session_state.current_pentagon = [1]*5
                    main_score = 1
                
                with engine.connect() as conn:
                    student_res = conn.execute(text("SELECT id FROM students WHERE email = :e"), {"e": user_email}).fetchone()
                    if not student_res:
                        conn.execute(text("INSERT INTO students (email) VALUES (:e)"), {"e": user_email})
                        conn.commit()
                        student_id = conn.execute(text("SELECT id FROM students WHERE email = :e"), {"e": user_email}).fetchone()[0]
                    else: student_id = student_res[0]
                    
                    conn.execute(text("""
                        INSERT INTO decision_logs (student_id, module_name, action_json, reflection_text)
                        VALUES (:sid, :mod, :action, :refl)
                    """), {
                        "sid": student_id, "mod": st.session_state.config['title'],
                        "action": json.dumps({"ai_score": main_score, "dim_scores": st.session_state.current_pentagon}),
                        "refl": reasoning
                    })
                    conn.commit()

                st.session_state.history.append(f"Attempt {st.session_state.turn}: {reasoning}")
                
                # Logic: If student gets a 4 or 5, they pass. Otherwise, one more attempt
                if main_score >= 4 or st.session_state.turn >= 2:
                    st.session_state.game_active, st.session_state.show_eval = False, True
                else:
                    st.session_state.turn += 1
                    st.warning("💡 **AI Feedback:** Your analysis is a good start, but lacks technical or systemic depth based on the module's target. Refine your explanation below.")
                st.rerun()

    if st.session_state.show_eval:
        st.header("🧠 GAIEL Master Evaluation")
        render_pentagon_chart(st.session_state.current_pentagon)
        eval_text = call_gaiel_ai("evaluation", {}, {}, "Expert", " | ".join(st.session_state.history))
        st.write(eval_text)
        if st.button("Finish"): st.session_state.clear(); st.rerun()

# --- TAB 3: CLASS ANALYTICS ---
with tabs[2]:
    st.header("📈 Research Performance: Attempt Density")
    with engine.connect() as conn:
        df = pd.read_sql("SELECT module_name, action_json, timestamp FROM decision_logs", conn)
    
    if not df.empty:
        plot_data = []
        for _, row in df.iterrows():
            aj = row['action_json'] if isinstance(row['action_json'], dict) else json.loads(row['action_json'])
            plot_data.append({
                "Puzzle": row['module_name'],
                "Score": aj.get('dim_scores', [1,1,1,1,1])[2], # Plotting Strategic axis
                "Timestamp": row['timestamp']
            })
        
        # Jitter strip plot showing density
        fig = px.strip(pd.DataFrame(plot_data), x="Puzzle", y="Score", color="Puzzle", 
                       title="Cognitive Performance (Density View)", stripmode="overlay")
        
        fig.update_layout(xaxis_tickangle=-45)
        fig.update_yaxes(range=[0, 6], dtick=1)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.write("No research data recorded.")