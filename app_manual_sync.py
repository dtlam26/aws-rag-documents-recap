from botoUtils import *
from botocore.exceptions import ClientError

def sync_knowledge_base(kb_id, ds_id, progress_callback=None):
    """Sync knowledge base with polling"""
    success, result = start_ingestion_job(kb_id, ds_id)
    if not success:
        return False, f"Fail when starting sync: {result}"
    
    job_id = result
    if progress_callback:
        progress_callback(0, f"Syncing... Job ID: {job_id}")
    
    # Poll for status
    max_attempts = 60  # 5 minutes max
    attempt = 0
    while attempt < max_attempts:
        status = get_ingestion_job_status(kb_id, ds_id, job_id)
        if status == 'COMPLETE':
            return True, "✅ Sync complete"
        elif status == 'FAILED':
            return False, "❌ Sync fail"
        elif status in ['STOPPED']:
            return False, f"⚠️ Sync stop [status]: {status}"
        
        if progress_callback:
            progress = min((attempt + 1) / max_attempts, 0.99)
            progress_callback(progress, f"Syncing... Job ID: {status}")
        
        time.sleep(5)
        attempt += 1
    
    return False, "Timeout: Sync is too long"

def retrieve_and_generate(question, kb_id, model_arn):
    """Call Bedrock RetrieveAndGenerate API"""
    bedrock_runtime = get_bedrock_agent_runtime_client()
    try:
        response = bedrock_runtime.retrieve_and_generate(
            input={'text': question},
            retrieveAndGenerateConfiguration={
                'type': 'KNOWLEDGE_BASE',
                'knowledgeBaseConfiguration': {
                    'knowledgeBaseId': kb_id,
                    'modelArn': model_arn
                }
            }
        )
        return True, response
    except ClientError as e:
        return False, str(e)

def retrieve_only(question, kb_id):
    """Call Bedrock Retrieve API"""
    bedrock_runtime = get_bedrock_agent_runtime_client()
    try:
        response = bedrock_runtime.retrieve(
            knowledgeBaseId= kb_id,
            retrievalQuery={'text': question}
        )
        return True, response
    except ClientError as e:
        return False, str(e)

def parse_citations(citations):
    """Parse citations from response"""
    parsed = []
    for citation in citations:
        retrieved_refs = citation.get('retrievedReferences', [])
        for ref in retrieved_refs:
            location = ref.get('location', {})
            s3_location = location.get('s3Location', {})
            uri = s3_location.get('uri', '')
            
            # Extract filename from S3 URI
            filename = uri.split('/')[-1] if uri else 'Unknown'
            
            # Get content snippet
            content = ref.get('content', {})
            text = content.get('text', '')
            
            parsed.append({
                'filename': filename,
                'uri': uri,
                'text': text[:500] + '...' if len(text) > 500 else text  # Truncate long text
            })
    return parsed

def display_success_answer(answer, response):
    # Extract answer
    st.markdown(answer)
    
    # Parse citations
    citations = response.get('citations', [])
    parsed_citations = parse_citations(citations)
    
    # Show citations
    if parsed_citations:
        with st.expander("📚 Citations", expanded=True):
            for i, citation in enumerate(parsed_citations, 1):
                st.markdown(f"""
                **{i}. {citation['filename']}**
                
                > {citation['text']}
                
                🔗 `{citation['uri']}`
                
                ---
                """)
    
    # Add to history
    st.session_state.chat_history.append({
        'role': 'assistant',
        'content': answer,
        'citations': parsed_citations
    })

def display_fail_answer(response):
    error_msg = f"❌ Error: {response}"
    st.error(error_msg)
    st.session_state.chat_history.append({
        'role': 'assistant',
        'content': error_msg
    })

def main():
    # Page configuration
    st.set_page_config(
        page_title="RAG Demo",
        layout="wide",
        page_icon="🤖"
    )

    # Initialize session state for chat history
    if 'chat_history' not in st.session_state:
        st.session_state.chat_history = []


    # Sidebar with configuration
    with st.sidebar:
        st.header("Configuration")
        st.markdown(f"""
        **Region:** `{AWS_REGION}`  
        **S3 Bucket:** `{S3_BUCKET_NAME or "Non-initialized"}`  
        **Knowledge Base ID:** `{KNOWLEDGE_BASE_ID or "Non-initialized"}`  
        **Data Source ID:** `{DATA_SOURCE_ID or "Non-initialized"}`  
        **Model:** `{MODEL_ARN.split('/')[-1] if MODEL_ARN else "Non-initialized"}`
        """)
        
        st.markdown("---")
        configure = st.button("Check Configuration", type="primary")
        if (configure):
            check_configuration_info()

        model_arn_check = st.button("Check Model ARN", type="primary")
        if (model_arn_check):
            check_model_arn()

        eligible_model_arn_check = st.button("Check Eligile Model", type="primary")
        if (eligible_model_arn_check):
            check_eligible_model()

    # Create 2 tabs
    tab_upload, tab_chat = st.tabs(["📄 Upload Documents", "💬 Q&A Chat"])

    # ==================== TAB 1: UPLOAD ====================
    with tab_upload:
        st.header("📄 Upload to S3")
        
        # File uploader
        uploaded_file = st.file_uploader(
            "Choose file",
            # type=['txt', 'docx'],
            help="Supported docs: TXT, DOCX"
        )
        
        if uploaded_file is not None:
            st.info(f"📁 Chosen File: **{uploaded_file.name}** ({uploaded_file.size:,} bytes)")
            
            col1, col2 = st.columns(2)
            
            with col1:
                if st.button("📤 Upload", type="primary"):
                    with st.spinner("Uploading..."):
                        success, message = upload_to_s3(uploaded_file, S3_BUCKET_NAME)
                        if success:
                            st.success(message)
                            st.session_state['upload_success'] = True
                            st.session_state['uploaded_filename'] = uploaded_file.name
                        else:
                            st.error(message)
            
            with col2:
                # Auto-sync option
                auto_sync = st.checkbox("Auto sync Knowledge Base after uploaded", value=True)
            
            # Show sync button if upload was successful
            if st.session_state.get('upload_success', False):
                st.markdown("---")
                
                if auto_sync or st.button("🔄 Sync Knowledge Base"):
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    def update_progress(progress, text):
                        progress_bar.progress(progress)
                        status_text.text(text)
                    
                    success, message = sync_knowledge_base(
                        KNOWLEDGE_BASE_ID,
                        DATA_SOURCE_ID,
                        update_progress
                    )
                    
                    if success:
                        progress_bar.progress(1.0)
                        st.success(message)
                        st.session_state['upload_success'] = False  # Reset
                    else:
                        st.error(message)
        
        # Show uploaded files (optional)
        st.markdown("---")
        st.subheader("📋 Uploaded Files")
        try:
            s3_client = get_s3_client()
            response = s3_client.list_objects_v2(Bucket=S3_BUCKET_NAME, MaxKeys=10)
            
            if 'Contents' in response:
                for obj in response['Contents']:
                    st.text(f"📄 {obj['Key']} ({obj['Size']:,} bytes)")
            else:
                st.info("Empty")
        except ClientError as e:
            st.warning(f"Fail to list files in S3: {str(e)}")

    # ==================== TAB 2: CHAT ====================
    with tab_chat:
        st.header("💬 Q&A RAG")
        for message in st.session_state.chat_history:
            with st.chat_message(message['role']):
                st.markdown(message['content'])
                
                # Show citations if available
                if 'citations' in message and message['citations']:
                    with st.expander("📚 Citations", expanded=False):
                        for i, citation in enumerate(message['citations'], 1):
                            st.markdown(f"""
                            **{i}. {citation['filename']}**
                            
                            > {citation['text']}
                            
                            🔗 `{citation['uri']}`
                            
                            ---
                            """)
        
        # Chat input
        question = st.chat_input("Type here...")
        
        if question:
            # Display user question
            with st.chat_message("user"):
                st.markdown(question)
            
            # Add to history
            st.session_state.chat_history.append({
                'role': 'user',
                'content': question
            })
            
            # Get answer
            with st.chat_message("assistant"):
                with st.spinner("Responding..."):
                    success, response = retrieve_and_generate(
                        question,
                        KNOWLEDGE_BASE_ID,
                        MODEL_ARN
                    )
                    
                    if success:
                        # Extract answer
                        answer = response['output']['text']
                        display_success_answer(answer, response)
                    else:
                        display_fail_answer(response)
                        st.info("Retry with Retrieve Only")

                        success, response = retrieve_only(
                            question,
                            KNOWLEDGE_BASE_ID
                        )

                        if success:
                        # Extract answer
                            # show all answer
                            #answer = '\n'.join([r['content']['text'] for r in response['retrievalResults']])
                            
                            # show highest score answer
                            answer = response['retrievalResults'][0]['content']['text']
                            display_success_answer(answer, response)
                        else:
                            display_fail_answer(response)

        # Clear chat button
        if st.session_state.chat_history:
            if st.button("🗑️ Empty chat history"):
                st.session_state.chat_history = []
                st.rerun()

    # Footer
    st.markdown("---")
    st.markdown("""
    <div style="text-align: center; color: #666;">
        <p>RAG Demo AWS Bedrock Knowledge Base | Powered by Dtlam26</p>
    </div>
    """, unsafe_allow_html=True)

if __name__ == "__main__":
    main()