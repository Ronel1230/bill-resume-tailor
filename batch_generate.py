#!/usr/bin/env python3
"""
Batch resume generator script.
Generates multiple resumes concurrently using the resume service.
No limit on the number of resumes - process as many as needed in parallel.
"""

import asyncio
import json
import argparse
import sys
from pathlib import Path
from typing import List, Dict, Any
from dotenv import load_dotenv

# Load environment variables
load_dotenv(Path(__file__).parent / ".env")

# Add the app directory to path
sys.path.insert(0, str(Path(__file__).parent / "app"))

from resume_service import tailor_resume, list_profile_ids

async def generate_resumes(requests: List[Dict[str, Any]], output_dir: str = "generated_resumes") -> None:
    """
    Generate multiple resumes concurrently.
    
    Args:
        requests: List of dicts with keys: profile, jd, template, jobTitle, companyName, promptKind
        output_dir: Directory to save the generated PDFs
    """
    output_path = Path(output_dir)
    output_path.mkdir(exist_ok=True)
    
    tasks = []
    request_info = []
    for idx, req in enumerate(requests):
        profile = req.get("profile", "").strip()
        jd = req.get("jd", "").strip()
        template = req.get("template", "Resume").strip()
        job_title = req.get("jobTitle", "").strip()
        company_name = req.get("companyName", "").strip()
        prompt_kind = req.get("promptKind", "general").strip()
        
        if not all([profile, jd, job_title, company_name]):
            print(f"⚠ Skipping request {idx + 1}: incomplete data")
            continue
        
        print(f"📝 Queueing {idx + 1}: {profile} → {job_title} at {company_name}")
        request_info.append((idx + 1, profile, job_title, company_name))
        tasks.append((tailor_resume(profile, jd, template, job_title, company_name, prompt_kind), idx + 1))
    
    if not tasks:
        print("❌ No valid requests to process.")
        return
    
    print(f"\n🚀 Generating {len(tasks)} resumes concurrently...")
    print(f"⏱️ Individual timeout: 5 minutes per resume, batch timeout: 30 minutes total\n")
    
    try:
        # Create tasks with individual timeouts
        async def _timeout_task(task, idx):
            try:
                result = await asyncio.wait_for(task, timeout=300)  # 5 minute timeout per resume
                return result, None
            except asyncio.TimeoutError:
                return None, f"Request {idx}: Timeout after 5 minutes"
            except Exception as e:
                return None, f"Request {idx}: {type(e).__name__}: {str(e)[:100]}"
        
        wrapped_tasks = [_timeout_task(task[0], task[1]) for task in tasks]
        results = await asyncio.wait_for(asyncio.gather(*wrapped_tasks), timeout=1800)  # 30 minute batch timeout
        
        successful = 0
        failed = 0
        
        for result, idx in zip(results, [t[1] for t in tasks]):
            pdf_result, error = result
            if error:
                print(f"❌ {error}")
                failed += 1
            else:
                pdf_bytes, filename = pdf_result
                file_path = output_path / filename
                with open(file_path, "wb") as f:
                    f.write(pdf_bytes)
                print(f"✅ Request {idx}: {file_path}")
                successful += 1
        
        print(f"\n📊 Results: {successful} succeeded, {failed} failed")
        
    except asyncio.TimeoutError:
        print("❌ Batch generation timed out after 30 minutes")
    except Exception as error:
        print(f"❌ Batch generation failed: {error}")

def main():
    parser = argparse.ArgumentParser(description="Generate multiple resumes concurrently")
    parser.add_argument("--config", required=True, help="JSON config file with list of resume requests")
    parser.add_argument("--output", default="generated_resumes", help="Output directory for PDFs")
    
    args = parser.parse_args()
    
    try:
        # First, get available profiles
        available_profiles = set(list_profile_ids())
        print(f"📋 Available profiles: {available_profiles}")
        
        with open(args.config, "r", encoding="utf-8") as f:
            config = json.load(f)
        
        if not isinstance(config, list):
            print("❌ Config file must contain a list of resume requests")
            sys.exit(1)
            
        if not config:
            print("❌ Config file is empty")
            sys.exit(1)
        
        # Validate profiles
        invalid_profiles = []
        for req in config:
            profile = req.get("profile", "").strip()
            if profile and profile not in available_profiles:
                invalid_profiles.append(profile)
        
        if invalid_profiles:
            print(f"❌ Invalid profiles: {invalid_profiles}")
            print(f"Available profiles: {available_profiles}")
            sys.exit(1)
            
        print(f"✓ All {len(config)} profiles are valid")
        asyncio.run(generate_resumes(config, args.output))
        
    except FileNotFoundError:
        print(f"❌ Config file not found: {args.config}")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"❌ Invalid JSON in config file: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n⚠️ Batch generation interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Fatal error: {e}")
        sys.exit(1)