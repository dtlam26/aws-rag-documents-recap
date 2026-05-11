import json
import boto3
import os
from datetime import datetime
import logging

KNOWLEDGE_BASE_ID = os.environ.get('KNOWLEDGE_BASE_ID')
DATA_SOURCE_ID = os.environ.get('DATA_SOURCE_ID')
AWS_REGION = os.environ.get('AWS_REGION', 'eu-north-1')

logging.basicConfig(format="%(levelname)s:%(name)s:%(message)s")
bedrock_agent = boto3.client('bedrock-agent', region_name=AWS_REGION)

def lambda_handler(event, context):    
    try:
        logging.info(f"=== Lambda triggered at {datetime.now().isoformat()} ===")
        logging.debug(f"Event: {json.dumps(event, indent=2)}")
        
        for record in event.get('Records', []):
            """
            Config for only 1 S3
            """
            s3_info = record.get('s3', {})
            bucket_name = s3_info.get('bucket', {}).get('name')
            object_key = s3_info.get('object', {}).get('key')
                                    
            logging.debug(f"Bucket: {bucket_name}: file {object_key}")

            # Start ingestion job            
            response = bedrock_agent.start_ingestion_job(
                knowledgeBaseId=KNOWLEDGE_BASE_ID,
                dataSourceId=DATA_SOURCE_ID,
            )
            
            ingestion_job = response.get('ingestionJob', {})
            job_id = ingestion_job.get('ingestionJobId')
            job_status = ingestion_job.get('status')
            
            return {
                'statusCode': 200,
                'body': json.dumps({
                    'message': 'Ingestion job started successfully',
                    'jobId': job_id,
                    'bucket': bucket_name,
                    'key': object_key
                })
            } 
    
    except Exception as e:
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': str(e)
            })
        }
