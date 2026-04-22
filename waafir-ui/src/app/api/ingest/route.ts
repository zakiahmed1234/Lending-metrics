import { NextRequest, NextResponse } from 'next/server';
import fs from 'fs/promises';
import path from 'path';

export async function POST(req: NextRequest) {
  const formData = await req.formData();
  const preset = formData.get('preset') as string;
  const file = formData.get('file') as File;
  const type = formData.get('type') as string;
  let current_lender_id = formData.get('lender_id') as string;
  let api_key = formData.get('api_key') as string;

  const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';

  // Create lender if not exists (minimal version)
  if (!current_lender_id && type === 'borrowers') {
     try {
        const lenderRes = await fetch(`${API_BASE_URL}/lenders`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ lender_name: 'Manual Upload' }),
        });
        const lenderData = await lenderRes.json();
        if (lenderRes.ok) {
            current_lender_id = lenderData.resource_id;
            api_key = lenderData.data.lender_api_key;
        }
     } catch (e) {
         console.error("Lender creation failed", e);
     }
  }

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

    const response = await fetch(`${API_BASE_URL}/csv-uploads/${targetEndpoint}`, {
      method: 'POST',
      body: uploadFormData,
    });

    const result = await response.json();
    if (!response.ok) {
      return NextResponse.json(result, { status: response.status });
    }

    return NextResponse.json({ ...result, lender_id: current_lender_id, api_key: api_key });
  } catch (error: any) {
    console.error('Ingestion error:', error);
    return NextResponse.json({ error: error.message }, { status: 500 });
  }
}
