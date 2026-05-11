import streamlit as st
import boto3
import os
import time
import json
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration from environment
AWS_REGION = os.getenv('AWS_REGION', '')
S3_BUCKET_NAME = os.getenv('S3_BUCKET_NAME', '')
KNOWLEDGE_BASE_ID = os.getenv('KNOWLEDGE_BASE_ID', '')
DATA_SOURCE_ID = os.getenv('DATA_SOURCE_ID', '')
MODEL_ARN = os.getenv('MODEL_ARN', '')

# Initialize AWS clients
@st.cache_resource
def get_s3_client():
    """Initialize S3 client"""
    return boto3.client('s3', region_name=AWS_REGION)

@st.cache_resource
def get_bedrock_client():
    """Initialize Bedrock Agent client"""
    return boto3.client('bedrock', region_name=AWS_REGION)

@st.cache_resource
def get_bedrock_runtime_client():
    """Initialize Bedrock Agent client"""
    return boto3.client('bedrock-runtime', region_name=AWS_REGION)

@st.cache_resource
def get_bedrock_agent_client():
    """Initialize Bedrock Agent client"""
    return boto3.client('bedrock-agent', region_name=AWS_REGION)

@st.cache_resource
def get_bedrock_agent_runtime_client():
    """Initialize Bedrock Agent Runtime client"""
    return boto3.client('bedrock-agent-runtime', region_name=AWS_REGION)

def upload_to_s3(uploaded_file, bucket_name):
    """Upload file to S3 bucket"""
    s3_client = get_s3_client()
    try:
        s3_client.upload_fileobj(uploaded_file, bucket_name, uploaded_file.name)
        return True, f"File '{uploaded_file.name}' is uploaded!"
    except ClientError as e:
        return False, f"Fail: {str(e)}"

def start_ingestion_job(kb_id, ds_id):
    """Start knowledge base ingestion job"""
    bedrock_agent = get_bedrock_agent_client()
    try:
        response = bedrock_agent.start_ingestion_job(
            knowledgeBaseId=kb_id,
            dataSourceId=ds_id
        )
        return True, response['ingestionJob']['ingestionJobId']
    except ClientError as e:
        return False, str(e)

def get_ingestion_job_status(kb_id, ds_id, job_id):
    """Get ingestion job status"""
    bedrock_agent = get_bedrock_agent_client()
    try:
        response = bedrock_agent.get_ingestion_job(
            knowledgeBaseId=kb_id,
            dataSourceId=ds_id,
            ingestionJobId=job_id
        )
        return response['ingestionJob']['status']
    except ClientError as e:
        return None

def check_configuration_info():
    """Get current configuration"""
    session = boto3.Session()
    sts = boto3.client('sts')
    identity = sts.get_caller_identity()

    st.success(f"""Config : \n
        Profile: {session.profile_name} \n
        Region: {session.region_name} \n
        Account: {identity['Account']} \n
        ARN: {identity['Arn']}
    """)
    
    bedrock_agent = get_bedrock_agent_client()
    try:
        response = bedrock_agent.list_knowledge_bases()
        kbs = response.get('knowledgeBaseSummaries', [])
        info = ""
        for kb in kbs:
            info += f"  ID: {kb['knowledgeBaseId']}, Name: {kb['name']}\n"
        st.success(f"Found {len(kbs)} knowledge bases:\n{response}")
    except bedrock_agent.exceptions.AccessDeniedException as e:
        st.error("ACCESS DENIED - You lack IAM permissions! to access knowledge bases")
    except Exception as e:
        st.error(f"Error: {e}")

def check_model_arn():
    """Get available models"""
    bedrock_client = get_bedrock_client()
    response = bedrock_client.list_foundation_models()
    mds = response['modelSummaries']
    info = ""
    for model in mds:
        print(model['modelArn'])
        if (model['modelArn'] == MODEL_ARN):
            st.success(f"Found request models")
            return
    st.error(f"The request models is not found")

def check_eligible_model():
    """Find which model is available for invocation"""
    bedrock_client = get_bedrock_client()
    try:
        response = bedrock_client.list_foundation_models()
        
        print("=== Models Available to Your Account ===\n")
        for model in response.get('modelSummaries', []):
            model_id = model.get('modelId', 'N/A')
            model_name = model.get('modelName', 'N/A')
            provider = model.get('providerName', 'N/A')
            
            # Try to invoke to check access
            bedrock_runtime = get_bedrock_runtime_client()
            found = False
            try:
                # Simple test invocation
                if 'claude' in model_id.lower():
                    body = {
                        "anthropic_version": "bedrock-2023-05-31",
                        "max_tokens": 10,
                        "messages": [{"role": "user", "content": "Hi"}]
                    }
                else:
                    body = {"inputText": "Hi"}
                
                bedrock_runtime.invoke_model(
                    modelId=model_id,
                    body=json.dumps(body)
                )
                status = "✅ ACCESSIBLE"

            except Exception as e:
                status = f"❌ {str(e)[:500]}..."
            
            print(f"{model_name} ({provider})")
            print(f"   ID: {model_id}")
            print(f"   Status: {status}\n")
            if (found):
                break
            
    except Exception as e:
        print(f"Error listing models: {e}")

