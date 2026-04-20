import { NextRequest, NextResponse } from 'next/server';
import fs from 'fs/promises';
import path from 'path';

export async function POST(req: NextRequest) {
  console.log("--- /api/ingest HIT ---");
  const formData = await req.formData();
  const preset = formData.get('preset') as string;
  const file = formData.get('file') as File;
  const type = formData.get('type') as string;

  const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
  const MASTER_API_KEY = process.env.MASTER_API_KEY || 'dog123';
  let DEMO_LENDER_API_KEY = (formData.get('api_key') as string) || process.env.DEMO_LENDER_API_KEY;
  let current_lender_id = formData.get('lender_id') as string;

  console.log(`Ingest Details: preset=${preset}, type=${type}, lender_id=${current_lender_id}, api_key_present=${!!DEMO_LENDER_API_KEY}`);

  // 1. Create Lender if we don't have an API key or if requested
  if (!DEMO_LENDER_API_KEY && type === 'borrowers') {
    try {
      const presetPath = path.join(process.cwd(), 'public', 'presets', preset, `lender.csv`);
      const fileBuffer = await fs.readFile(presetPath);
      const csvContent = fileBuffer.toString();
      const lines = csvContent.split('\n');
      const headers_row = lines[0].split(',');
      const values_row = lines[1].split(',');
      const lenderPayload: any = {};
      headers_row.forEach((h, i) => {
        lenderPayload[h.trim()] = values_row[i].trim();
      });

      const lenderRes = await fetch(`${API_BASE_URL}/lenders`, {
        method: 'POST',
        headers: {
          'X-Master-API-Key': MASTER_API_KEY,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(lenderPayload),
      });
      const lenderData = await lenderRes.json();
      if (lenderRes.ok) {
        DEMO_LENDER_API_KEY = lenderData.data.lender_api_key;
        current_lender_id = lenderData.resource_id;
      }
    } catch (e) {
      console.error('Lender creation failed:', e);
    }
  }

  const headers = {
    'X-API-Key': DEMO_LENDER_API_KEY || '',
    'X-Master-API-Key': MASTER_API_KEY,
  };

  const endpointMapping: Record<string, string> = {
    borrowers: 'borrowers',
    loans: 'loan',
    actual_payments: 'payment',
    scheduled_repayments: 'scheduled-repayment',
    collateral: 'collateral',
    collateral_valuation: 'collateral-valuation',
  };

  const targetEndpoint = endpointMapping[type];
  if (!targetEndpoint) {
    return NextResponse.json({ error: `Unknown file type: ${type}` }, { status: 400 });
  }

  const url = `${API_BASE_URL}/csv-uploads/${targetEndpoint}`;

  try {
    let fileToUpload: Blob;
    let fileName: string;

    if (preset) {
      const presetPath = path.join(process.cwd(), 'public', 'presets', preset, `${type}.csv`);
      const fileBuffer = await fs.readFile(presetPath);
      fileToUpload = new Blob([fileBuffer], { type: 'text/csv' });
      fileName = `${type}.csv`;
    } else if (file) {
      fileToUpload = file;
      fileName = file.name;
    } else {
      return NextResponse.json({ error: 'No file or preset provided' }, { status: 400 });
    }

    const uploadFormData = new FormData();
    uploadFormData.append('file', fileToUpload, fileName);

    const response = await fetch(url, {
      method: 'POST',
      headers,
      body: uploadFormData,
      signal: AbortSignal.timeout(300000), // 5 minutes
    });

    const result = await response.json();

    if (!response.ok) {
      return NextResponse.json(result, { status: response.status });
    }

    return NextResponse.json({ ...result, lender_id: current_lender_id, api_key: DEMO_LENDER_API_KEY });
  } catch (error: any) {
    console.error('Ingestion error:', error);
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
